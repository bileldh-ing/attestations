"""Point d'entrée ASGI de développement : Streamlit + API d'authentification sur la même origine.

    uvicorn asgi:app --port 8501        (ou : python asgi.py)

En production, Caddy route /auth/* vers le conteneur « auth-api » et le reste vers
Streamlit (voir deploy/Caddyfile) ; ce fichier n'est alors pas utilisé.
"""
from starlette.routing import Mount

import streamlit as st

from auth_api.main import create_subapp

app = st.App("app.py", routes=[Mount("/auth", app=create_subapp())])

if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8501)
