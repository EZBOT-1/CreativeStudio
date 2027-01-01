"""Private child process. No TCP listener, dynamic imports or user-provided commands."""
import json
import sys
import traceback
from pathlib import Path

def serve():
    for line in sys.stdin.buffer:
        envelope=json.loads(line)
        folder=Path(envelope['folder'])
        result={'ok':False}
        try:
            request=json.loads((folder/'request.json').read_text(encoding='utf-8'))
            if request['adapter']=='birefnet':
                from engine_matte import infer
                infer(folder,request)
            elif request['adapter'] in ('piper-tts','transformers-tts','diffusers','transformers-music','diffusers-audio','transformers'):
                from universal_worker import run
                run(request,cache=True)
            else:
                raise ValueError('Unsupported persistent worker.')
            result['ok']=True
        except Exception:
            traceback.print_exc()
            sys.stderr.flush()
        reply=folder/'engine-reply.json'
        temp=reply.with_suffix('.tmp')
        temp.write_text(json.dumps(result),encoding='utf-8')
        temp.replace(reply)
        if not result['ok']:return

if __name__=='__main__':serve()
