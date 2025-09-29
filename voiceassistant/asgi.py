"""
ASGI config for voiceassistant project.

It exposes the ASGI callable as a module-level variable named ``application``.

For more information on this file, see
https://docs.djangoproject.com/en/5.0/howto/deployment/asgi/
"""

import os
from channels.routing import ProtocolTypeRouter, URLRouter
from channels.auth import AuthMiddlewareStack
from django.core.asgi import get_asgi_application
from django.urls import path
from voiceapp.consumers import VoiceSocket
from django.conf import settings
from django.contrib.staticfiles.handlers import ASGIStaticFilesHandler

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'voiceassistant.settings')

django_asgi_app = get_asgi_application()
if settings.DEBUG:
	# Serve static files (e.g., worklet JS) in development under ASGI
	django_asgi_app = ASGIStaticFilesHandler(django_asgi_app)

websocket_urlpatterns = [
    path('ws/voice/', VoiceSocket.as_asgi()),
]

application = ProtocolTypeRouter({
    'http': django_asgi_app,
    'websocket': AuthMiddlewareStack(
        URLRouter(websocket_urlpatterns)
    ),
})
