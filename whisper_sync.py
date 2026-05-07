"""whisper_sync.py - OpenAI Whisper로 가사 자동 동기화

원리:
    1) whisper-timestamped로 한국어 음성을 단어 단위 타임스탬프와 함께 인식
    2) Whisper의 음절 합계가 가사 음절 수와 일치하면 순서대로 매핑
    3) 각 절의 시작 시각 + 음절 단위 박자 패턴을 자동 생성
    4) lyric.txt 갱신 (원본은 .bak으로 백업)

사용법:
    python whisper_sync.py [music.mp3] [lyric.txt] [model_size]
    model_size: tiny, base, small, medium(기본), large-v3
"""
import os
import sys
import shutil
import json


def _syl_count(text):
    return sum(1 for ch in text if not ch.isspace())


def parse_lyrics(path):
    items = []
    with open(path, "r", encoding="utf-8") as f:
        for raw in f:
            line = raw.rstrip("\n").strip()
            if not line:
                continue
            parts = [p.strip() for p in line.split(",")]
            if len(parts) < 2:
                continue
            text = parts[0]
            try:
                start = float(parts[1])
            except ValueError:
                continue
            rhythm = parts[2] if len(parts) >= 3 else ""
            end = None
            if len(parts) >= 4 and parts[3]:
                try:
                    end = float(parts[3])
                except ValueError:
                    pass
            items.append({"text": text, "start": start, "rhythm": rhythm, "end": end})
    return items


def write_lyrics(path, items):
    with open(path, "w", encoding="utf-8") as f:
        for it in items:
            t = f"{it['start']:.2f}".rstrip("0").rstrip(".")
            if not t:
                t = "0"
            end_str = ""
            if it.get("end") is not None:
                e = f"{it['end']:.2f}".rstrip("0").rstrip(".")
                end_str = f", {e}"
            if it["rhythm"]:
                f.write(f"{it['text']}, {t}, {it['rhythm']}{end_str}\n")
            elif end_str:
                # 박자패턴 없이 종료만 줄 경우 빈 자리 채우기
                f.write(f"{it['text']}, {t}, {end_str.lstrip(', ')}\n")
            else:
                f.write(f"{it['text']}, {t}\n")


def whisper_transcribe(mp3_path, model_size="medium", initial_prompt=None):
    """whisper-timestamped로 전사. 곡 길이 이후 환각은 필터."""
    import whisper_timestamped as whisper
    print(f"[Whisper] {model_size} 모델 로드 (처음만 다운로드)...", flush=True)
    model = whisper.load_model(model_size, device="cpu")
    print("[Whisper] 오디오 분석 중...", flush=True)
    audio = whisper.load_audio(mp3_path)
    duration = len(audio) / 16000.0
    # large 계열은 VAD 끄고 대신 initial_prompt 사용 (segment 분할이 다름)
    if "large" in model_size:
        vad = False
    else:
        vad = False
        try:
            import auditok  # noqa
            vad = "auditok"
        except ImportError:
            pass
    result = whisper.transcribe(
        model, audio, language="ko",
        vad=vad,
        no_speech_threshold=0.5,
        condition_on_previous_text=False,
        initial_prompt=initial_prompt,
        verbose=False,
    )
    # 곡 길이 이후 환각 제거
    segs = []
    for seg in result.get("segments", []):
        if seg["start"] > duration:
            continue
        words = [w for w in seg.get("words", []) if w["start"] <= duration]
        seg["words"] = words
        segs.append(seg)
    return segs, duration


def adjust_first_word_silence(words):
    """첫 단어가 silence padding을 포함한 경우 시작 시각 보정.

    첫 단어의 길이가 다른 단어들 평균의 1.8배를 초과하면,
    그 단어의 음절수에 맞는 평균 길이로 시작 시각을 추정.
    """
    if len(words) < 3:
        return words
    other_durs = [w["end"] - w["start"] for w in words[1:]]
    if not other_durs:
        return words
    other_syl = [_syl_count(w["text"]) or 1 for w in words[1:]]
    avg_per_syl = sum(other_durs) / max(sum(other_syl), 1)

    w0 = words[0]
    w0_dur = w0["end"] - w0["start"]
    w0_syl = max(_syl_count(w0["text"]), 1)
    expected = avg_per_syl * w0_syl
    if w0_dur > expected * 1.8:
        new_start = max(0.0, w0["end"] - expected)
        print(
            f"[adjust] 첫 단어 '{w0['text']}' silence 보정: "
            f"{w0['start']:.2f} → {new_start:.2f} (예상 길이 {expected:.2f}s)"
        )
        w0["start"] = new_start
    return words


def split_words_to_verses(all_words, verse_syl_counts):
    """전체 Whisper 단어 리스트를 음절 수 기준으로 절(verse)별로 분할."""
    verses = []
    idx = 0
    for need in verse_syl_counts:
        got = 0
        verse_words = []
        while idx < len(all_words) and got < need:
            w = all_words[idx]
            verse_words.append(w)
            got += _syl_count(w["text"])
            idx += 1
        if got != need:
            return None  # 음절 수가 안 맞음
        verses.append(verse_words)
    return verses


def compute_syl_times(seg, lyric_text):
    """세그먼트의 단어별 [start,end]에 lyric_text의 음절을 순서대로 매핑.

    Whisper 단어들의 음절 합 == lyric 음절 수 일 때만 신뢰성 있는 매핑.
    그렇지 않으면 None 반환 → 호출 측에서 균등 분배 폴백.
    """
    words = seg.get("words", [])
    if not words:
        return None
    lyric_syl = _syl_count(lyric_text)
    whisper_syl_total = sum(_syl_count(w["text"]) for w in words)
    if whisper_syl_total != lyric_syl or lyric_syl == 0:
        return None

    times = []
    for w in words:
        n = _syl_count(w["text"])
        if n == 0:
            continue
        per = (w["end"] - w["start"]) / n
        for k in range(n):
            times.append(w["start"] + k * per)
    return times


def to_rhythm_pattern(syl_times, seg_end):
    """음절 시각 리스트 -> 상대 박자 패턴(공백 구분 문자열)"""
    if len(syl_times) < 1:
        return ""
    diffs = []
    for k in range(len(syl_times) - 1):
        diffs.append(syl_times[k + 1] - syl_times[k])
    last = seg_end - syl_times[-1]
    if last <= 0.05:
        last = diffs[-1] if diffs else 0.5
    diffs.append(last)
    # 최소값으로 정규화 후 0.1 단위 반올림
    pos = [d for d in diffs if d > 0.05]
    if not pos:
        return ""
    base = min(pos)
    rel = []
    for d in diffs:
        v = d / base
        v = round(v * 2) / 2  # 0.5 단위 스냅
        v = max(0.5, v)
        rel.append(v)
    return " ".join(f"{x:g}" for x in rel)


def whisper_sync(mp3_path, lyric_path, model_size="medium"):
    items = parse_lyrics(lyric_path)
    if not items:
        print("가사 파일이 비어 있습니다.")
        return

    # 가사 텍스트를 initial_prompt로 사용해 인식 정확도 향상
    initial_prompt = " ".join(it["text"] for it in items)

    segments, duration = whisper_transcribe(mp3_path, model_size, initial_prompt=initial_prompt)
    print(f"[Whisper] {len(segments)}개 세그먼트 (곡길이 {duration:.2f}s)")
    for seg in segments:
        print(f"   {seg['start']:.2f}-{seg['end']:.2f}: {seg.get('text','').strip()}")

    # 모든 단어를 시간 순으로 펼치기 (segment 경계 무시)
    all_words = []
    for seg in segments:
        for w in seg.get("words", []):
            if _syl_count(w["text"]) > 0:
                all_words.append({
                    "start": w["start"], "end": w["end"], "text": w["text"],
                })
    all_words.sort(key=lambda w: w["start"])

    # 첫 단어의 silence padding 보정
    all_words = adjust_first_word_silence(all_words)

    # 음절 수로 절 분할 시도
    verse_syl_counts = [_syl_count(it["text"]) for it in items]
    verses_words = split_words_to_verses(all_words, verse_syl_counts)

    new_items = []
    if verses_words is not None:
        print(f"[OK] 음절수 매칭 성공: {verse_syl_counts}")
        for i, (item, vwords) in enumerate(zip(items, verses_words)):
            if not vwords:
                new_items.append(item)
                continue
            new_start = vwords[0]["start"]
            verse_end = vwords[-1]["end"]
            # 음절별 시각
            syl_times = []
            for w in vwords:
                n = _syl_count(w["text"])
                per = (w["end"] - w["start"]) / n if n > 0 else 0
                for k in range(n):
                    syl_times.append(w["start"] + k * per)
            new_rhythm = to_rhythm_pattern(syl_times, verse_end)
            print(f"  L{i+1}: {item['start']:>5.1f} → {new_start:>5.2f}  end={verse_end:.2f}  | rhythm: {new_rhythm}")
            new_items.append({
                "text": item["text"], "start": new_start,
                "rhythm": new_rhythm, "end": verse_end,
            })
    else:
        # 폴백: 세그먼트 1:1 매칭
        print("[fallback] 음절수 미일치, 세그먼트별 1:1 매칭")
        n = min(len(segments), len(items))
        for i, item in enumerate(items):
            if i >= n:
                new_items.append(item)
                continue
            seg = segments[i]
            first_word = seg["words"][0] if seg.get("words") else None
            new_start = first_word["start"] if first_word else seg["start"]
            syl_times = compute_syl_times(seg, item["text"])
            new_rhythm = item["rhythm"]
            if syl_times:
                new_rhythm = to_rhythm_pattern(syl_times, seg["end"])
            print(f"  L{i+1}: {item['start']:>5.1f} → {new_start:>5.2f}")
            new_items.append({
                "text": item["text"], "start": new_start, "rhythm": new_rhythm,
            })

    bak = lyric_path + ".bak"
    if not os.path.exists(bak):
        shutil.copy2(lyric_path, bak)
        print(f"\n[backup] {bak}")
    write_lyrics(lyric_path, new_items)
    print(f"[saved]  {lyric_path}")


if __name__ == "__main__":
    mp3 = sys.argv[1] if len(sys.argv) > 1 else "music.mp3"
    lyr = sys.argv[2] if len(sys.argv) > 2 else "lyric.txt"
    model_size = sys.argv[3] if len(sys.argv) > 3 else "medium"
    if not os.path.exists(mp3):
        print(f"MP3 없음: {mp3}")
        sys.exit(1)
    if not os.path.exists(lyr):
        print(f"가사 파일 없음: {lyr}")
        sys.exit(1)
    whisper_sync(mp3, lyr, model_size)
