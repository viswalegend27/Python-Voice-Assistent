from django.shortcuts import render


def index(request):
	return render(request, "voiceapp/index.html")

# Create your views here.
