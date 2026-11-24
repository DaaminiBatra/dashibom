"""How well does listening mode tell the learner's voice from other people's?

Folder layout (16 kHz WAV, a few seconds each; record with any phone app):
    ml/speaker_clips/enroll/   3-4 clips of you reading sentences
    ml/speaker_clips/me/       10+ other clips of you (different days/rooms)
    ml/speaker_clips/other/    10+ clips of other people (with their permission)

Run from backend/:  python ../ml/speaker_eval.py ../ml/speaker_clips

Prints the equal error rate (EER), and the false-accept / false-reject rates at
the threshold the app would actually use. Recordings stay on your machine.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app import voiceprint as vp  # noqa: E402


def load(folder: Path):
    return [vp.read_wav(p.read_bytes()) for p in sorted(folder.glob("*.wav"))]


def scores(clips, centre):
    return [vp.cosine(e, centre) for c in clips if (e := vp.embed(c)) is not None]


def main(root: str) -> None:
    root = Path(root)
    print_ = vp.enroll(load(root / "enroll"))
    me, other = scores(load(root / "me"), print_["vector"]), scores(load(root / "other"), print_["vector"])
    if not me or not other:
        print("Need clips in both me/ and other/.")
        return
    eer, t = vp.equal_error_rate(me, other)
    thr = print_["threshold"]
    far = sum(s >= thr for s in other) / len(other)
    frr = sum(s < thr for s in me) / len(me)
    print(f"clips: me={len(me)} other={len(other)}")
    print(f"EER = {eer:.1%} (at similarity {t:.3f})")
    print(f"app threshold {thr:.3f}: other people kept {far:.1%}, your speech dropped {frr:.1%}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else str(Path(__file__).parent / "speaker_clips"))
