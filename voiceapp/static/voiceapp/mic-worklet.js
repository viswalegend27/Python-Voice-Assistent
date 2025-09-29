class MicProcessor extends AudioWorkletProcessor {
  process(inputs, outputs, parameters) {
    const input = inputs[0];
    if (input && input[0] && input[0].length) {
      // Post Float32Array for mono channel 0 to main thread
      // Copy to avoid referencing the internal buffer
      this.port.postMessage(input[0].slice(0));
    }
    // Keep processor alive
    return true;
  }
}

registerProcessor('mic-processor', MicProcessor);
