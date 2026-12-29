import argparse
from getpass import getuser
from pathlib import Path

import uvicorn

from autorizacao import ContextoUsuario, PERMISSOES
from database import BancoDados
from .api import criar_app


def main():
    parser = argparse.ArgumentParser(description="ResolveAI 0.8 · painel local")
    parser.add_argument("--perfil", choices=tuple(PERMISSOES), default="consulta")
    parser.add_argument("--banco", type=Path)
    parser.add_argument("--porta", type=int, default=8000)
    args = parser.parse_args()
    app = criar_app(banco=BancoDados(args.banco), usuario=ContextoUsuario(getuser(), args.perfil))
    uvicorn.run(app, host="127.0.0.1", port=args.porta, proxy_headers=False)


if __name__ == "__main__":
    main()
