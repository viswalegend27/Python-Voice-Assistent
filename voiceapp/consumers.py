import os
import json
import asyncio
import base64
from channels.generic.websocket import AsyncWebsocketConsumer
from google import genai

MODEL = "models/gemini-2.0-flash-exp"
SEND_RATE = 16000
RECV_RATE = 24000


class VoiceSocket(AsyncWebsocketConsumer):
    async def connect(self):
        await self.accept()
        api_key = os.getenv("GEMINI_API_KEY")
        self.client = genai.Client(api_key=api_key, http_options={"api_version": "v1beta"})
        self.session = None
        self.session_cm = None
        self.live_conn = None
        self.recv_task = None
        self.last_audio_sent = None  # Track last audio to prevent duplicates
        self.assistant_transcript_buffer = ""
        self.input_transcript_buffer = ""
        await self._start_session()

    async def disconnect(self, close_code):
        if self.recv_task:
            self.recv_task.cancel()
        if self.session:
            try:
                await self.session.aclose()
            except Exception:
                pass

    async def receive(self, bytes_data=None, text_data=None):
        # Expect small JSON control messages or raw audio chunks from browser
        if text_data:
            try:
                msg = json.loads(text_data)
                if msg.get("type") == "control" and msg.get("action") == "reset":
                    await self._restart_session()
                    return
            except json.JSONDecodeError:
                pass
        
        if bytes_data:
            # Browser sends 16kHz 16-bit PCM mono frames
            await self._send_audio(bytes_data)

    async def _start_session(self):
        if self.recv_task is None or self.recv_task.done():
            self.recv_task = asyncio.create_task(self._receive_loop())

    async def _open_session(self):
        config = {
            "generation_config": {"response_modalities": ["AUDIO"]},
            "speech_config": {"voice_config": {"prebuilt_voice_config": {"voice_name": "Puck"}}},
            "input_audio_transcription": {},
            "output_audio_transcription": {},
            "system_instruction": {"parts": [{"text": "You are a concise helpful voice assistant."}]},
        }
        self.live_conn = self.client.aio.live
        self.session_cm = self.live_conn.connect(model=MODEL, config=config)
        self.session = await self.session_cm.__aenter__()
        await self.send(text_data=json.dumps({"type": "status", "state": "ready"}))

    async def _restart_session(self):
        try:
            if self.recv_task:
                self.recv_task.cancel()
            self.recv_task = None
            if self.session:
                await self.session.aclose()
            self.session = None
            self.last_audio_sent = None
            self.assistant_transcript_buffer = ""
            self.input_transcript_buffer = ""
        except Exception:
            pass
        await self._start_session()

    async def _send_audio(self, pcm_bytes: bytes):
        try:
            if self.session:
                await self.session.send(input={
                    "data": pcm_bytes,
                    "mime_type": f"audio/pcm;rate={SEND_RATE}",
                })
        except Exception as e:
            await self.send(text_data=json.dumps({"type": "error", "message": str(e)}))

    async def _receive_loop(self):
        while True:
            try:
                if not self.session:
                    await self._open_session()
                
                # Reset buffers when starting new session
                self.assistant_transcript_buffer = ""
                self.input_transcript_buffer = ""
                
                # Consume responses from the live session until it ends
                async for response in self.session.receive():
                    sc = getattr(response, "server_content", None)
                    if not sc:
                        continue
                    
                    # Handle model audio - prevent duplicates
                    mt = getattr(sc, "model_turn", None)
                    if mt:
                        for part in getattr(mt, "parts", []):
                            blob = getattr(part, "inline_data", None) or getattr(part, "inlineData", None)
                            if blob:
                                data = getattr(blob, "data", None)
                                if data:
                                    audio = data if isinstance(data, bytes) else base64.b64decode(data)
                                    # Check for duplicate audio
                                    if audio != self.last_audio_sent:
                                        await self.send(bytes_data=audio)
                                        self.last_audio_sent = audio
                    
                    # Handle transcriptions with proper buffering
                    input_trans = getattr(sc, "input_transcription", None)
                    if input_trans and hasattr(input_trans, "text") and input_trans.text:
                        new_text = input_trans.text
                        if new_text != self.input_transcript_buffer:
                            self.input_transcript_buffer = new_text
                            await self.send(text_data=json.dumps({
                                "type": "input_transcription", 
                                "text": new_text
                            }))
                    
                    output_trans = getattr(sc, "output_transcription", None)
                    if output_trans and hasattr(output_trans, "text") and output_trans.text:
                        new_text = output_trans.text
                        if new_text != self.assistant_transcript_buffer:
                            self.assistant_transcript_buffer = new_text
                            await self.send(text_data=json.dumps({
                                "type": "output_transcription", 
                                "text": new_text
                            }))
                            
            except asyncio.CancelledError:
                return
            except Exception as e:
                # Surface error but keep websocket alive; will attempt a fresh session.
                try:
                    await self.send(text_data=json.dumps({"type": "error", "message": str(e)}))
                except Exception:
                    pass
            finally:
                # Ensure current session is closed before restarting loop
                if self.session:
                    try:
                        await self.session.aclose()
                    except Exception:
                        pass
                self.session = None
                self.last_audio_sent = None
                self.assistant_transcript_buffer = ""
                self.input_transcript_buffer = ""
                # Inform client we are ready again (new turn)
                try:
                    await self.send(text_data=json.dumps({"type": "status", "state": "ready"}))
                except Exception:
                    # If websocket is gone, exit loop
                    return