"""Punto de entrada: ``python -m metronome_bpm`` (interfaz) o modos de diagnóstico."""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys
import time


def _list_devices() -> int:
    from metronome_bpm.audio.capture import list_loopback_devices
    from metronome_bpm.audio.click import list_output_devices

    print("Loopback (audio a analizar):")
    for name in list_loopback_devices():
        print(f"  - {name}")
    print("\nSalidas (para el clic):")
    for dev in list_output_devices():
        print(f"  - {dev.label}")
    return 0


def _debug_capture(device: str | None, seconds: float) -> int:
    """Imprime el BPM estimado del loopback cada segundo, sin interfaz."""
    from metronome_bpm.analysis.analyzer import StreamingAnalyzer
    from metronome_bpm.audio.capture import DEFAULT_SR, LoopbackCapture

    def show(r):
        bpm = f"{r.bpm:6.1f} BPM ({r.confidence:.0%})" if r.bpm else "   --- BPM      "
        beat = f"último beat hace {(r.time - r.last_beat_time) * 1000:4.0f} ms (fuerza {r.beat_strength:.1f})" if r.last_beat_time else ""
        print(f"rms={r.rms:.4f}{' [silencio]' if r.silent else ''}  {bpm}  {beat}", flush=True)

    errors = []
    cap = LoopbackCapture(StreamingAnalyzer(DEFAULT_SR), show, device, on_error=errors.append)
    cap.start()
    print("Analizando el audio del sistema… pon música. Ctrl+C para salir.", flush=True)
    try:
        end = time.monotonic() + seconds if seconds > 0 else float("inf")
        while time.monotonic() < end and cap.is_alive():
            time.sleep(0.2)
    except KeyboardInterrupt:
        pass
    cap.stop()
    if errors:
        print(f"Error: {errors[0]}", file=sys.stderr)
        return 1
    return 0


async def _debug_media(seconds: float) -> int:
    """Imprime la canción que reporta el sistema y el BPM encontrado."""
    from metronome_bpm.lookup.service import BpmLookupService
    from metronome_bpm.media.factory import create_provider

    provider = create_provider()
    print(f"Proveedor de sesión de medios: {provider.name}")
    await provider.start()
    lookup = BpmLookupService()
    last_key = object()
    end = time.monotonic() + seconds if seconds > 0 else float("inf")
    try:
        while time.monotonic() < end:
            np = await provider.get_now_playing()
            key = np.track_key if np else None
            if key != last_key:
                last_key = key
                if np is None:
                    print("(sin sesión)")
                else:
                    print(f"[{np.app}] {np.artist} — {np.title}  ({np.status.value})", flush=True)
                    res = await lookup.lookup(np.artist, np.title)
                    print(f"    BPM: {res.bpm:.1f} ({res.source}: {res.artist} — {res.title})" if res else "    BPM: no encontrado")
            await asyncio.sleep(1.0)
    except (KeyboardInterrupt, asyncio.CancelledError):
        pass
    finally:
        await provider.close()
        await lookup.aclose()
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="metronome-bpm", description="Metrónomo que sigue la música que suena en el PC.")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--list-devices", action="store_true", help="lista dispositivos de loopback y de salida")
    group.add_argument("--debug-capture", action="store_true", help="muestra el BPM estimado del loopback en consola")
    group.add_argument("--debug-media", action="store_true", help="muestra la canción detectada y su BPM en consola")
    parser.add_argument("--device", help="dispositivo loopback para --debug-capture")
    parser.add_argument("--seconds", type=float, default=0, help="duración de los modos de diagnóstico (0 = hasta Ctrl+C)")
    parser.add_argument("-v", "--verbose", action="store_true", help="registro detallado")
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    if args.list_devices:
        return _list_devices()
    if args.debug_capture:
        return _debug_capture(args.device, args.seconds)
    if args.debug_media:
        try:
            return asyncio.run(_debug_media(args.seconds))
        except KeyboardInterrupt:
            return 0

    from metronome_bpm.app import run_gui

    return run_gui()


if __name__ == "__main__":
    sys.exit(main())
