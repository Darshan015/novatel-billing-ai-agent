import os
import socket
from dotenv import load_dotenv
from sqlalchemy.engine import make_url

load_dotenv()

for key in ["SUPABASE_DATABASE_URL", "BILLING_DATABASE_URL"]:

    print(f"\nChecking {key}")

    url = make_url(os.environ[key])

    print(f"Host: {url.host}")
    print(f"Port: {url.port}")
    print(f"Username: {url.username}")
    print(f"Database: {url.database}")

    try:
        ip = socket.gethostbyname(url.host)
        print(f"Resolved IP: {ip}")

    except socket.gaierror as e:
        print(f"DNS resolution failed: {e}")

    from pathlib import Path

url = make_url(os.environ["BILLING_DATABASE_URL"])

cert_path = url.query.get("sslrootcert")

print("Certificate path:", cert_path)

if cert_path:
    print("Certificate exists:", Path(cert_path).is_file())