"""Processo do ditado: lê o caminho de um áudio por linha e devolve o texto. Usa só o modelo que já está no computador."""
import ctypes
import json
import os
import sys

# Com o computador cheio de render, núcleos demais brigando entre si faziam 10 s de fala passar de 2 minutos.
os.environ.update(HF_HUB_OFFLINE='1', OMP_WAIT_POLICY='PASSIVE', KMP_BLOCKTIME='0')


def na_frente():
    """Um pouco acima dos renders: são poucos segundos, com o dono esperando."""
    try:
        k = ctypes.windll.kernel32
        k.GetCurrentProcess.restype, k.SetPriorityClass.argtypes = ctypes.c_void_p, [ctypes.c_void_p, ctypes.c_uint]
        k.SetPriorityClass(k.GetCurrentProcess(), 0x8000)
    except (AttributeError, OSError):
        pass


def main():
    modelo, falha = None, ''
    na_frente()
    try:
        from faster_whisper import WhisperModel
        modelo = WhisperModel('small', device='cpu', compute_type='int8', cpu_threads=4, local_files_only=True)
    except Exception as e:
        falha = f'{type(e).__name__}: {str(e)[:200]}'
    for linha in sys.stdin:
        try:
            if not modelo:
                raise RuntimeError(falha)
            partes, _ = modelo.transcribe(json.loads(linha), language='pt', beam_size=5, vad_filter=True, condition_on_previous_text=False)
            r = {'texto': ' '.join(p.text.strip() for p in partes if p.no_speech_prob < .8).strip()}
        except Exception as e:
            r = {'erro': f'{type(e).__name__}: {str(e)[:200]}'}
        print(json.dumps(r, ensure_ascii=False), flush=True)
        if not modelo:
            return


if __name__ == '__main__':
    main()
