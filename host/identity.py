"""Generate a local server identity and pin its certificate on the display over USB."""
import ssl
import os
import ipaddress
from datetime import datetime, timezone
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID
from private import STATE, save, load

CERT = STATE / "server.pem"
KEY = STATE / "server-key.pem"
UNLOCK = STATE / "tls.dpapi"

def identity():
    if not CERT.exists():
        key = ec.generate_private_key(ec.SECP256R1())
        name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "orbit.local")])
        # The device does not have a battery-backed real-time clock.
        cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
                .public_key(key.public_key()).serial_number(x509.random_serial_number())
                .not_valid_before(datetime(1999,1,1,tzinfo=timezone.utc))
                .not_valid_after(datetime(2048,1,1,tzinfo=timezone.utc))
                .add_extension(x509.BasicConstraints(ca=True,path_length=0),critical=True)
                .add_extension(x509.SubjectAlternativeName([x509.DNSName("orbit.local")]),critical=False)
                .sign(key, hashes.SHA256()))
        unlock = os.urandom(32).hex().encode()
        save(UNLOCK, unlock)
        KEY.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                          serialization.BestAvailableEncryption(unlock)))
        CERT.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    return ssl.PEM_cert_to_DER_cert(CERT.read_text(encoding="ascii"))

def server_context():
    identity()
    ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version=ssl.TLSVersion.TLSv1_2
    ctx.load_cert_chain(str(CERT),str(KEY),password=load(UNLOCK))
    return ctx

def local_address(ip):
    addr = ipaddress.ip_address(ip)
    return addr.is_private and not addr.is_multicast and not addr.is_unspecified
