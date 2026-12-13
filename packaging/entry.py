"""Entry point for packaged builds (PyInstaller)."""
import os
import sys
from pathlib import Path

LINUX_CA_BUNDLES = (
    "/etc/ssl/certs/ca-certificates.crt",  # Debian, Ubuntu, Arch
    "/etc/pki/tls/certs/ca-bundle.crt",  # Fedora, RHEL
    "/var/lib/ca-certificates/ca-bundle.pem",  # openSUSE
    "/etc/ssl/cert.pem",  # Alpine and others
)


def configure_linux_ca_store():
    """Use the host's trusted CA bundle rather than build-host OpenSSL paths."""
    if not sys.platform.startswith("linux"):
        return
    # Explicit overrides may intentionally select a different trust store.
    if "SSL_CERT_FILE" in os.environ or "SSL_CERT_DIR" in os.environ:
        return
    for candidate in LINUX_CA_BUNDLES:
        if Path(candidate).is_file():
            os.environ["SSL_CERT_FILE"] = candidate
            if Path("/etc/ssl/certs").is_dir():
                os.environ["SSL_CERT_DIR"] = "/etc/ssl/certs"
            return


def check_live_https(report):
    """Exercise the live provider from the verified package build."""
    import json
    from urllib.error import HTTPError
    from companion.tls import open_live_feed

    origin = "https://ntfy.pokemmotools.org"
    checks = (
        (13, "/alphapings,swarmpings/json?since=12h", True),
        (14, "/alphapings/json?since=12h", True),
        (15, "/swarmpings/json?since=12h", True),
        (11, "/alphapings/json?poll=1", False),
        (12, "/swarmpings/json?poll=1", False),
    )
    failure = 0
    for code, path, streaming in checks:
        try:
            with open_live_feed(origin + path, timeout=20) as response:
                if response.status != 200:
                    raise ValueError(f"Expected HTTP 200, got {response.status}")
                if streaming:
                    frame = json.loads(response.readline(65536))
                    if frame.get("event") not in ("open", "keepalive", "message"):
                        raise ValueError("Unexpected Alphapedia stream frame")
        except HTTPError as error:
            report(f"Packaged Alphapedia HTTPS HTTP {error.code} {path}")
            failure = failure or code
        except (OSError, ValueError, AttributeError) as error:
            report(f"Packaged Alphapedia HTTPS {path}: {type(error).__name__}: {error}")
            failure = failure or code
        else:
            report(f"Packaged Alphapedia HTTPS HTTP 200 {path}")
    if failure:
        raise SystemExit(failure)


def update_error(message: str):
    """Visible failure for windowed packaged executables; no profile access."""
    try:
        from PySide6.QtCore import QLocale, Qt
        from PySide6.QtWidgets import QApplication, QMessageBox
        from companion.localization import native_text
        app = QApplication.instance() or QApplication([sys.argv[0]])
        lang = QLocale.system().name().split("_")[0]
        dialog = QMessageBox()
        dialog.setWindowTitle("PokeMMO Companion")
        dialog.setIcon(QMessageBox.Icon.Warning)
        dialog.setTextFormat(Qt.TextFormat.PlainText)
        dialog.setText(native_text("Companion update could not be completed", lang))
        dialog.setInformativeText(native_text("Keep all update backups. Close other Companion processes and review the recovery information before trying again.", lang))
        dialog.setDetailedText(str(message)[:2000])
        dialog.exec()
    except Exception:
        print(str(message), file=sys.stderr)


def check_library_codecs():
    """Exercise the shipped plugins and portable transfer in disposable storage."""
    import base64
    import tempfile
    from io import BytesIO
    from PIL import Image, __version__
    from companion.config import make_paths
    from companion.storage import Storage
    from companion.services.library import MediaService, NotesService
    from companion.services.notes_zip import export_zip, import_zip

    if __version__ != "12.3.0":
        raise RuntimeError("Unexpected Pillow build")
    with tempfile.TemporaryDirectory(prefix="Companion codec check ") as tmp:
        paths = make_paths(Path(tmp))
        db = Storage(paths.db, paths.backups)
        try:
            notes, media = NotesService(db), MediaService(db, paths)
            originals = {}
            for fmt in ("PNG", "JPEG", "GIF", "WEBP"):
                buf = BytesIO()
                Image.new("RGB", (4, 3), "blue").save(buf, format=fmt)
                raw = buf.getvalue()
                mid = media.add("probe." + fmt.lower(), base64.b64encode(raw).decode("ascii"))["id"]
                originals[mid] = raw
                notes.create({"title": fmt, "body": f"![test](/media/{mid})"})
            archive = export_zip(notes, media, library=True)
            copies, _ = import_zip(notes, media, archive, include_guides=True)
            files = {r["id"]: media.path(r["id"])[0].read_bytes()
                     for r in db.query("SELECT id FROM media") if r["id"] not in originals}
            if (len(copies) != 4 or sorted(files.values()) != sorted(originals.values())
                    or any(not any(f"/media/{mid}" in note["body"] for note in copies) for mid in files)):
                raise RuntimeError("Frozen Library picture round trip failed")
        finally:
            db.close()


def packaged_main():
    configure_linux_ca_store()
    if sys.argv[1:] == ["--check-library-codecs"]:
        check_library_codecs()
        return
    if sys.argv[1:] == ["--check-tls-trust"]:
        import ssl

        context = ssl.create_default_context()
        if (context.verify_mode != ssl.CERT_REQUIRED or not context.check_hostname
                or not context.cert_store_stats()["x509_ca"]):
            raise SystemExit("Packaged HTTPS trust store unavailable or verification disabled")
        from companion.tls import live_https_context

        if sys.platform == "win32":
            import truststore

            live_context = live_https_context()
            if (not isinstance(live_context, truststore.SSLContext)
                    or live_context.verify_mode != ssl.CERT_REQUIRED or not live_context.check_hostname):
                raise SystemExit("Packaged Windows live HTTPS verification unavailable")
        if probe_report := os.environ.get("COMPANION_LIVE_HTTPS_REPORT"):
            # The frozen Windows app has no console attached.
            with Path(probe_report).open("w", encoding="utf-8") as stream:
                check_live_https(lambda message: print(message, file=stream))
        print("Packaged HTTPS trust store: OK")
        return 0
    if len(sys.argv) == 3 and sys.argv[1] == "--internal-update-health":
        from companion.services.update_health import probe
        return probe(Path(sys.argv[2]))
    if len(sys.argv) > 1 and sys.argv[1] == "--internal-update-helper":
        from companion.services.update_coordinator import helper_main
        try:
            return helper_main(sys.argv[2:])
        except Exception as exc:
            update_error(str(exc))
            return 2
    from companion.__main__ import main
    from companion.services.install_guard import packaged_location, installation_guard

    install = packaged_location()
    if install is None:
        return main()
    # All normal packaged processes, including --check and watcher, hold
    # a shared installation guard. No real profile is opened when an
    # exclusive helper or unresolved pending transaction exists.
    from contextlib import ExitStack
    with ExitStack() as stack:
        try:
            stack.enter_context(installation_guard(install, exclusive=False))
        except (OSError, ValueError) as exc:
            update_error(str(exc))
            return 2
        return main()


if __name__ == "__main__":
    sys.exit(packaged_main())
