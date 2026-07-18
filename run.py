"""Ponto de entrada local: python run.py

Escuta em 0.0.0.0 para o celular na mesma Wi-Fi poder acessar.
"""
import socket

from app import create_app

app = create_app()


def _ip_local() -> str:
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except OSError:
        return "127.0.0.1"


if __name__ == "__main__":
    porta = 5001
    ip = _ip_local()
    print()
    print("  Agenda Escolar")
    print("  --------------")
    print(f"  Neste PC:     http://127.0.0.1:{porta}")
    print(f"  No celular:   http://{ip}:{porta}")
    print("  (celular na mesma Wi-Fi do computador)")
    print("  Ctrl+C para encerrar")
    print()
    app.run(host="0.0.0.0", debug=True, port=porta)
