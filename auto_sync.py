"""auto_sync.py - librosa 기반 자동 박자 동기화 도구

사용법:
    python auto_sync.py [music.mp3] [lyric.txt]

원리:
    1) librosa.onset.onset_detect로 음향 onset(음절 시작점) 감지
    2) 가사 파일의 각 절(line) 시작 시각을 가장 가까운 onset에 자동 스냅
    3) 절 안에서 검출된 onset 수가 음절 수와 같으면 박자 패턴까지 재계산

검출된 onset 정보를 콘솔에 출력하고 lyric.txt를 갱신합니다.
원본은 lyric.txt.bak으로 백업.
"""
import os
import sys
import shutil

import numpy as np

try:
    import librosa
except ImportError:
    print("librosa가 설치되어 있지 않습니다.  pip install librosa  실행 후 다시 시도하세요.")
    sys.exit(1)


def detect_onsets(mp3_path, sr=22050, delta=0.15, wait=5):
    """오디오 파일에서 onset 시각(초) 배열 반환"""
    y, sr = librosa.load(mp3_path, sr=sr)
    y_harm, _ = librosa.effects.hpss(y)
    onset_env = librosa.onset.onset_strength(y=y_harm, sr=sr)
    onsets = librosa.onset.onset_detect(
        onset_envelope=onset_env, sr=sr, units="time",
        delta=delta, wait=wait,
    )
    duration = len(y) / sr
    return list(onsets), duration


def parse_lyrics(path):
    """lyric.txt 파싱 -> [(text, start, rhythm_str_or_None)]"""
    items = []
    with open(path, "r", encoding="utf-8") as f:
        for raw in f:
            line = raw.rstrip("\n")
            if not line.strip():
                continue
            parts = [p.strip() for p in line.split(",")]
            if len(parts) < 2:
                continue
            text = parts[0]
            try:
                start = float(parts[1])
            except ValueError:
                continue
            rhythm_str = parts[2] if len(parts) >= 3 else ""
            items.append((text, start, rhythm_str))
    return items


def write_lyrics(path, items):
    with open(path, "w", encoding="utf-8") as f:
        for text, start, rhythm_str in items:
            t = f"{start:.2f}".rstrip("0").rstrip(".") if "." in f"{start:.2f}" else f"{int(start)}"
            if rhythm_str:
                f.write(f"{text}, {t}, {rhythm_str}\n")
            else:
                f.write(f"{text}, {t}\n")


def snap_to_nearest(onsets, target, max_gap=2.0):
    """target 시각에서 ±max_gap초 이내 가장 가까운 onset 반환. 없으면 None."""
    if not onsets:
        return None
    arr = np.array(onsets)
    diffs = np.abs(arr - target)
    idx = int(np.argmin(diffs))
    if diffs[idx] <= max_gap:
        return float(arr[idx])
    return None


def syllable_count(text):
    return sum(1 for ch in text if not ch.isspace())


def auto_rhythm_from_onsets(onsets_in_verse, syllables):
    """절 내부 onset이 음절 수와 같으면 onset 간격을 박자 비율로 변환."""
    if len(onsets_in_verse) != syllables or syllables < 2:
        return None
    diffs = np.diff(onsets_in_verse)
    # 마지막 음절의 길이는 알 수 없으므로 평균을 사용
    last = float(np.mean(diffs))
    rel = list(diffs) + [last]
    # 0.5 단위로 반올림(가독성)
    rel = [round(r * 2) / 2 for r in rel]
    rel = [max(0.5, r) for r in rel]
    return rel


def auto_sync(mp3_path, lyric_path, max_gap=2.5):
    print(f"[1] 오디오 분석:  {mp3_path}")
    onsets, duration = detect_onsets(mp3_path)
    print(f"    detected {len(onsets)} onsets, song duration = {duration:.2f}s")

    items = parse_lyrics(lyric_path)
    if not items:
        print("가사 파일에서 항목을 읽지 못했습니다.")
        return

    new_items = []
    for i, (text, start, rhythm_str) in enumerate(items):
        verse_end = items[i + 1][1] if i + 1 < len(items) else duration
        # 절 시작을 가장 가까운 onset에 스냅
        snapped = snap_to_nearest(onsets, start, max_gap=max_gap)
        new_start = snapped if snapped is not None else start
        # 절 범위 내 onset
        verse_onsets = [o for o in onsets if new_start - 0.2 <= o <= verse_end + 0.5]
        syl_n = syllable_count(text)

        new_rhythm = rhythm_str  # 기본은 기존 유지
        if len(verse_onsets) == syl_n:
            rel = auto_rhythm_from_onsets(verse_onsets, syl_n)
            if rel is not None:
                new_rhythm = " ".join(f"{r:g}" for r in rel)
                src = "auto"
            else:
                src = "kept"
        else:
            src = f"keep ({len(verse_onsets)} onsets vs {syl_n} syl)"

        diff_str = (
            f"{start:>5.1f} → {new_start:>5.2f}"
            if snapped is not None else f"{start:>5.1f} → kept"
        )
        print(f"  L{i+1} [{src:>10}]  {diff_str}  | {text}")
        new_items.append((text, new_start, new_rhythm))

    # 백업 후 저장
    bak = lyric_path + ".bak"
    if not os.path.exists(bak):
        shutil.copy2(lyric_path, bak)
        print(f"\n[2] 원본 백업:    {bak}")
    write_lyrics(lyric_path, new_items)
    print(f"[3] 갱신 완료:    {lyric_path}")


def main():
    mp3 = sys.argv[1] if len(sys.argv) > 1 else "music.mp3"
    lyr = sys.argv[2] if len(sys.argv) > 2 else "lyric.txt"
    if not os.path.exists(mp3):
        print(f"MP3 없음: {mp3}")
        sys.exit(1)
    if not os.path.exists(lyr):
        print(f"가사 파일 없음: {lyr}")
        sys.exit(1)
    auto_sync(mp3, lyr)


if __name__ == "__main__":
    main()
