"""resync_golden.py - 다중 앵커 박자 보정 (보수적 매칭)

원리:
  1) Whisper로 영상 전사 → 세그먼트(=대략 한 라인) 단위 [start, end, text]
  2) .ass 가사 N라인 vs Whisper 세그먼트 M개를 순서대로 매칭
     - 우선 1:1 순차 매칭, 텍스트 유사도 ≥ 임계값일 때만 앵커로 사용
     - 시간 윈도우(±8초) 안에 있어야 함
  3) 신뢰성 있는 앵커가 ≥3개면 구간별 선형 보간, 아니면 단순 offset
"""
import os
import re
import sys
from difflib import SequenceMatcher

THIS_DIR = os.path.dirname(os.path.abspath(__file__))


def parse_ass(path):
    items = []
    with open(path, "r", encoding="utf-8") as f:
        for ln in f:
            if not ln.startswith("Dialogue:"):
                continue
            parts = ln[len("Dialogue:"):].split(",", 9)
            if len(parts) < 10:
                continue
            def t2s(t):
                h, m, s = t.split(":")
                return int(h) * 3600 + int(m) * 60 + float(s)
            items.append({
                "text": parts[9].rstrip("\n"),
                "start": t2s(parts[1].strip()),
                "end":   t2s(parts[2].strip()),
            })
    return items


def normalize(text):
    text = text.lower()
    text = re.sub(r"[^a-z0-9가-힣\s]", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def whisper_transcribe(video_path, model_size="medium"):
    import whisper_timestamped as whisper
    print(f"[Whisper] {model_size} 모델 로드...", flush=True)
    model = whisper.load_model(model_size, device="cpu")
    print("[Whisper] 영상 음성 분석 중 (몇 분 걸림)...", flush=True)
    audio = whisper.load_audio(video_path)
    duration = len(audio) / 16000.0
    result = whisper.transcribe(
        model, audio, language="en",  # 곡이 대부분 영어
        vad=False, verbose=False,
        no_speech_threshold=0.6,
        condition_on_previous_text=False,
        initial_prompt="Golden by Huntrix song lyrics",
    )
    segs = []
    for seg in result.get("segments", []):
        if seg["start"] > duration:
            continue
        segs.append({
            "start": seg["start"],
            "end": seg["end"],
            "text": seg.get("text", "").strip(),
        })
    return segs, duration


def match_sequential(ass_lines, whisper_segs, time_window=10.0, min_score=0.45):
    """순차 1:1 매칭. 시간 윈도우 안의 가장 유사한 세그먼트만 앵커로."""
    anchors = []  # [(orig_start, new_start, orig_end, new_end, score, line_idx)]
    seg_idx = 0
    for li, line in enumerate(ass_lines):
        norm_line = normalize(line["text"])
        if not norm_line:
            continue
        # 시간 윈도우 안에서 검색
        best = None
        best_score = 0.0
        for si in range(seg_idx, len(whisper_segs)):
            seg = whisper_segs[si]
            if seg["start"] > line["start"] + time_window:
                break
            if seg["end"] < line["start"] - time_window:
                continue
            score = SequenceMatcher(None, norm_line, normalize(seg["text"])).ratio()
            if score > best_score:
                best_score = score
                best = si
        if best is not None and best_score >= min_score:
            seg = whisper_segs[best]
            anchors.append({
                "li": li,
                "score": best_score,
                "orig_start": line["start"],
                "new_start": seg["start"],
                "orig_end":   line["end"],
                "new_end":    seg["end"],
            })
            seg_idx = best + 1  # 그 다음 라인은 그 다음 세그먼트부터
    return anchors


def piecewise_linear_map(anchors, key_orig, key_new):
    """앵커들 사이는 선형 보간, 외삽 시는 slope=1 (offset만 유지)로 안전 처리."""
    pairs = sorted([(a[key_orig], a[key_new]) for a in anchors])
    if not pairs:
        return lambda t: t
    if len(pairs) == 1:
        delta = pairs[0][1] - pairs[0][0]
        return lambda t: t + delta

    def f(t):
        if t <= pairs[0][0]:
            # 첫 앵커 이전: offset만 유지(기울기 폭주 방지)
            o1, n1 = pairs[0]
            return n1 + (t - o1)
        if t >= pairs[-1][0]:
            # 마지막 앵커 이후: offset만 유지
            o1, n1 = pairs[-1]
            return n1 + (t - o1)
        for i in range(len(pairs) - 1):
            o1, n1 = pairs[i]
            o2, n2 = pairs[i + 1]
            if o1 <= t <= o2:
                if o2 == o1:
                    return n1
                frac = (t - o1) / (o2 - o1)
                return n1 + frac * (n2 - n1)
        return t
    return f


def main(video_path=None, out_path=None):
    base = THIS_DIR
    ass_path   = os.path.join(base, "golden.ass")
    if video_path is None:
        video_path = os.path.join(base, "golden_video.mp4")
    if out_path is None:
        out_path = os.path.join(base, "golden_lyric.txt")
    if not os.path.exists(ass_path) or not os.path.exists(video_path):
        print("필요 파일 없음")
        return

    items = parse_ass(ass_path)
    print(f"[1] .ass 파싱: {len(items)} 라인")

    segs, dur = whisper_transcribe(video_path)
    print(f"[2] Whisper 세그먼트: {len(segs)}개 (영상 {dur:.1f}s)")
    for i, s in enumerate(segs[:8]):
        print(f"   S{i+1}: {s['start']:.2f}-{s['end']:.2f}: {s['text'][:60]}")

    anchors = match_sequential(items, segs, time_window=10.0, min_score=0.6)
    print(f"[3] 앵커 {len(anchors)}/{len(items)} (텍스트 유사도 ≥0.60)")
    for a in anchors:
        print(f"   L{a['li']+1:>2} score={a['score']:.2f}  "
              f"{a['orig_start']:6.2f} → {a['new_start']:6.2f}")

    if len(anchors) >= 3:
        f_map = piecewise_linear_map(anchors, "orig_start", "new_start")
        print("[4] 구간별 선형 보간 적용 (start/end 동일 매핑으로 단조 증가 보장)")
    elif anchors:
        delta = anchors[0]["new_start"] - anchors[0]["orig_start"]
        f_map = lambda t: t + delta
        print(f"[4] 단순 offset {delta:+.2f}s")
    else:
        print("[4] 앵커 없음, 원본 유지")
        f_map = lambda t: t

    # 시작 시각을 단일 매핑 함수로 계산 + 단조 증가 강제
    new_starts = [max(0.0, f_map(it["start"])) for it in items]
    for i in range(1, len(new_starts)):
        if new_starts[i] < new_starts[i - 1] + 0.1:
            new_starts[i] = new_starts[i - 1] + 0.1

    # 끝 시각: 다음 라인 시작 또는 자체 매핑값 중 작은 것 (절대 다음 라인 시작 넘지 않게)
    new_ends = []
    for i, it in enumerate(items):
        own_end = max(new_starts[i] + 0.3, f_map(it["end"]))
        if i + 1 < len(items):
            cap = new_starts[i + 1] - 0.05
            new_ends.append(max(new_starts[i] + 0.3, min(own_end, cap)))
        else:
            new_ends.append(own_end)

    with open(out_path, "w", encoding="utf-8") as f:
        for it, ns, ne in zip(items, new_starts, new_ends):
            f.write(f"{it['text']}, {ns:.2f}, , {ne:.2f}\n")
    print(f"[5] 저장: {out_path}")


if __name__ == "__main__":
    vid = sys.argv[1] if len(sys.argv) > 1 else None
    out = sys.argv[2] if len(sys.argv) > 2 else None
    main(vid, out)
