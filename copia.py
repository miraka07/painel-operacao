"""Gera a pasta que vai para o GitHub: só o programa, sem dados, logins, contas nem caminhos deste computador.

  python copia.py [pasta de destino]     padrão: para-github, dentro da pasta do painel"""
import json
import re
import shutil
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
VAI = ['.gitignore', 'Abrir painel.bat', 'INSTALAR.md', 'LEIA-ME.md', 'config.exemplo.json', 'copia.py', 'extensao', 'painel', 'painel.py', 'programa', 'requirements.txt', 'web', 'whats']
FORA = shutil.ignore_patterns('node_modules', '__pycache__', 'Painel-*.exe', '*.db', '*.log', '*.bin')


def pessoais():
    """O que identifica o dono: emails, ids dos canais e das páginas, e as pastas do config.json."""
    c = json.loads((RAIZ / 'config.json').read_text(encoding='utf-8'))
    p = {x.get(k) for x in c['contas'] + c['canais'] for k in ('email', 'youtube_id', 'facebook_id')}
    p |= {c[k] for k in ('cofre', 'painel_canais', 'fb_engine', 'rotinas_json')} | {Path.home().as_posix(), str(Path.home())}
    return {str(x).lower() for x in p if x}


def main():
    destino = Path(sys.argv[1] if len(sys.argv) > 1 else RAIZ / 'para-github').resolve()
    if destino.exists() and any(x.name != '.git' for x in destino.iterdir()) and not (destino / 'copia.py').exists():
        sys.exit(f'{destino} tem outras coisas dentro. Escolha uma pasta vazia.')
    destino.mkdir(parents=True, exist_ok=True)
    for nome in VAI:
        de, para = RAIZ / nome, destino / nome
        if de.is_dir():
            shutil.copytree(de, para, ignore=FORA, dirs_exist_ok=True)
        else:
            shutil.copy2(de, para)
    procura, achados = pessoais(), []
    for f in destino.rglob('*'):
        if f.is_file() and '.git' not in f.relative_to(destino).parts:
            t = f.read_bytes().decode('utf-8', 'ignore').lower().replace('\\\\', '\\')
            achados += [f'{f.relative_to(destino)}: {p}' for p in procura if p in t]
            if f.suffix in ('.py', '.js', '.json', '.md', '.html', '.cs', '.bat', '.mjs') and f.name != 'package-lock.json':
                achados += [f'{f.relative_to(destino)}: parece email' for m in re.findall(r'[\w.]+@(?:gmail|hotmail|outlook)\.com', t)]
    if achados:
        sys.exit('NÃO envie para o GitHub. Achei dado pessoal em:\n' + '\n'.join(achados))
    print(f'Pronto: {destino}\n{sum(1 for f in destino.rglob("*") if f.is_file())} arquivos, nenhum dado pessoal encontrado.')


if __name__ == '__main__':
    main()
