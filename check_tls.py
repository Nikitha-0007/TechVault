"""Local-only authentication and encrypted snapshot recovery rehearsal."""

import datetime
import ipaddress
import os
import re
import secrets
import socket
import ssl
import tempfile
import threading
import time
from pathlib import Path
from unittest.mock import patch

import httpx
import uvicorn
from aiosmtpd.controller import Controller
from cryptography import x509
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa

import main as m


class Inbox:
    messages = []

    async def handle_DATA(self, server, session, envelope):
        assert session.ssl
        self.messages.append(envelope.content)
        return "250 Accepted"


def freeport():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


with tempfile.TemporaryDirectory() as folder:
    path = Path(folder)
    cert = path / "localhost.pem"
    key = path / "localhost.key"
    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    cn = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "localhost")])
    now = datetime.datetime.now(datetime.timezone.utc)
    signed = (
        x509.CertificateBuilder()
        .subject_name(cn)
        .issuer_name(cn)
        .public_key(private.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(minutes=5))
        .not_valid_after(now + datetime.timedelta(hours=1))
        .add_extension(
            x509.SubjectAlternativeName(
                [x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]
            ),
            critical=False,
        )
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .sign(private, hashes.SHA256())
    )
    cert.write_bytes(signed.public_bytes(serialization.Encoding.PEM))
    key.write_bytes(
        private.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(cert, key)
    mail = Controller(
        Inbox(),
        hostname="127.0.0.1",
        port=freeport(),
        tls_context=context,
        require_starttls=True,
    )
    with (
        patch.object(m, "db", path / "demo.db"),
        patch.object(m, "secure", True),
        patch.dict(
            os.environ,
            TV_SMTP_HOST="127.0.0.1",
            TV_SMTP_PORT=str(mail.port),
            TV_MAIL_FROM="local@example.org",
            TV_SMTP_USER="",
            TV_AUDIT_KEY=secrets.token_urlsafe(40),
            SSL_CERT_FILE=str(cert),
            TECHVAULT_KEY=Fernet.generate_key().decode(),
        ),
    ):
        port = freeport()
        api = uvicorn.Server(
            uvicorn.Config(
                m.app,
                host="127.0.0.1",
                port=port,
                ssl_keyfile=str(key),
                ssl_certfile=str(cert),
                log_level="error",
            )
        )
        t = threading.Thread(target=api.run, daemon=True)
        email = "demo@example.org"
        password = secrets.token_urlsafe()
        m.provision("demo", email, password, "Admin")
        mail.start()
        t.start()
        try:
            for _ in range(100):
                if api.started:
                    break
                time.sleep(0.1)
            with httpx.Client(
                base_url=f"https://127.0.0.1:{port}",
                verify=ssl.create_default_context(cafile=str(cert)),
                headers={"X-TechVault": "1"},
                trust_env=False,
                timeout=20,
            ) as c:
                assert (
                    c.post(
                        "/v1/login", json=dict(email=email, password=password)
                    ).status_code
                    == 200
                )
                code = re.search(rb"\b\d{6}\b", Inbox.messages[-1]).group().decode()
                r = c.post("/v1/verify", json=dict(email=email, code=code))
                assert (
                    r.status_code == 200
                    and "Secure" in r.headers["set-cookie"]
                    and "strict-transport-security" in r.headers
                )
                assert (
                    c.post(
                        "/v1/candidates",
                        json=dict(
                            email="person@example.org",
                            name="Example Person",
                            source="Test",
                        ),
                    ).status_code
                    == 201
                )
                assert c.post("/v1/forgot", json=dict(email=email)).status_code == 200
                token = re.search(rb"[\w-]{43}", Inbox.messages[-1]).group().decode()
                assert (
                    c.post(
                        "/v1/activate",
                        json=dict(ticket=token, password=secrets.token_urlsafe()),
                    ).status_code
                    == 200
                )
                assert c.get("/v1/candidates").status_code == 401
            print("HTTPS, secure cookies, STARTTLS OTP, recovery, revocation passed")
        finally:
            api.should_exit = True
            t.join(10)
            mail.stop()
        with m.transaction() as c:
            snapshot = Fernet(Fernet.generate_key())
            encrypted = snapshot.encrypt(c.serialize())
        restored = path / "recovered.db"
        restored.write_bytes(snapshot.decrypt(encrypted))
        with patch.object(m, "db", restored), m.transaction() as c:
            assert c.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
            assert not c.execute("PRAGMA foreign_key_check").fetchall()
            assert c.execute("SELECT count(*) FROM candidates").fetchone()[0] == 1
            assert m.audit_check(c)["invalid"] == 0
        print("SQLite encrypted backup restore passed")
