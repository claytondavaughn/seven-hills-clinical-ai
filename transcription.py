"""Opt-in synthetic-only file transcription. Disabled if no supported provider is configured."""
import base64
import binascii
import json
import os
import re
import secrets
import urllib.request
import boto3

from patient_store import Invalid

_AUDIO_TYPES = {
    'audio/webm': ('clip.webm', b'\x1a\x45\xdf\xa3'),
    'video/webm': ('clip.webm', b'\x1a\x45\xdf\xa3'),
    'audio/ogg': ('clip.ogg', b'OggS'),
    'audio/wav': ('clip.wav', b'RIFF'),
    'audio/mp4': ('clip.mp4', b'ftyp'),
}

def transcription_enabled():
    return os.getenv('SYNTHETIC_TRANSCRIPTION_PROVIDER') == 'openai'

def transcribe(encoded, media_type):
    if not transcription_enabled():
        raise Invalid('Provider transcription is disabled')
    if not isinstance(media_type,str) or media_type not in _AUDIO_TYPES:
        raise Invalid('Unsupported browser audio type')
    if not isinstance(encoded,str) or len(encoded)>1_067_000:
        raise Invalid('Use a shorter fictional recording')
    try:
        blob=base64.b64decode(encoded,validate=True)
    except (ValueError,binascii.Error):
        raise Invalid('Invalid audio encoding') from None
    filename,signature=_AUDIO_TYPES[media_type]
    start=4 if filename.endswith('.mp4') else 0
    if len(blob)<16 or len(blob)>800_000 or blob[start:start+len(signature)]!=signature:
        raise Invalid('Unsupported or oversized audio clip')
    model=os.getenv('OPENAI_TRANSCRIPTION_MODEL','gpt-transcribe')
    if not re.fullmatch(r'[a-zA-Z0-9._-]{1,80}',model):
        raise Invalid('Transcription model configuration is invalid')
    secret=boto3.client('secretsmanager').get_secret_value(SecretId=os.environ['OPENAI_SECRET_NAME'])
    key=json.loads(secret['SecretString'])['OPENAI_API_KEY']
    boundary=secrets.token_hex(24)
    preamble=(f'--{boundary}\r\nContent-Disposition: form-data; name="model"\r\n\r\n{model}\r\n'
              f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{filename}"\r\n'
              f'Content-Type: {media_type}\r\n\r\n')
    body=preamble.encode('ascii')+blob+f'\r\n--{boundary}--\r\n'.encode('ascii')
    request=urllib.request.Request('https://api.openai.com/v1/audio/transcriptions',data=body,
             headers={'Content-Type':f'multipart/form-data; boundary={boundary}','Authorization':'Bearer '+key},method='POST')
    with urllib.request.urlopen(request,timeout=24) as response:
        transcript=json.loads(response.read(120_000)).get('text')
    if not isinstance(transcript,str) or not transcript.strip() or len(transcript)>10_000:
        raise Invalid('No usable transcript returned. Use a shorter clip or type the findings.')
    return transcript
