# Python MP3 Karaoke Player with AI Voice Sync

Tkinter 기반 노래방 스타일 가사 동기 재생기. MP3 파일을 재생하면서 가사를 화면에 순차적으로 표시하고, OpenAI Whisper / librosa 기반 자동 박자 동기화 기능을 제공합니다. VLC를 임베드해 영상 + 가사 카라오케 모드도 지원합니다.

## 주요 기능

- **3줄 노래방 뷰**(이전/현재/다음) — Canvas 기반 부드러운 위로 스크롤, 음절별 색상 펄스
- **가사 박자 자동 동기화**
  - `auto_sync.py` — librosa onset detection (가벼움, ML 모델 불필요)
  - `whisper_sync.py` — OpenAI Whisper(medium) 한국어 음성 인식 + 단어 단위 타임스탬프 + 음절별 박자 패턴 자동 생성
- **AI 보이스 + 영상 모드** — VLC를 tkinter 캔버스에 임베드해서 영상 재생과 가사 표시
  - KJY 보이스 / Original 보컬 토글, 현재 시각 유지하며 미디어 + 가사 동시 전환
  - 다중 앵커 박자 보정(`golden/resync_golden.py`) — Whisper 세그먼트와 .ass 가사를 텍스트 유사도로 순차 매칭, 구간별 선형 보간
- **전체가사보기** — 별도 창에 모든 가사를 시간 정보와 함께 표시

## 가사 파일 포맷 (`lyric.txt`)

```
가사문구, 시작초[, 박자패턴[, 종료초]]
```

- `시작초`: 음악 재생 시작 후 이 줄을 화면에 표시할 시각 (초)
- `박자패턴` (선택): 공백 구분 숫자 — 각 음절의 상대 길이 (예: `1 1 1.5 0.7 0.7 1.5 ...`)
- `종료초` (선택): 이 줄이 끝나는 시각 — 다음 줄까지 무음/연주 구간이 길 때 사용

```
산토끼 토끼야 어디로 가느냐, 5.33, 1 1 1 1.5 1.5 1.5 1 1 1 1 1 1, 9.24
깡충깡충 뛰면서 어디를 가느냐, 9.54, 0.5 0.5 0.5 0.5 1 1 1 1.5 1.5 1.5 1 1 1, 13.62
```

## 설치

```bash
pip install pygame
pip install python-vlc                # 영상 재생 (VLC 데스크톱 앱 필요)
pip install librosa soundfile          # auto_sync (선택)
pip install whisper-timestamped auditok onnxruntime  # whisper_sync (선택)
```

VLC 데스크톱 앱: <https://www.videolan.org/vlc/>

## 실행

```bash
python mp3play_lyric.py
```

## 파일 구성

| 파일 | 설명 |
|---|---|
| `mp3play_lyric.py` | 메인 GUI |
| `mp3play.py` | 단순 MP3 재생 참고 코드 |
| `auto_sync.py` | librosa 기반 절 시작 시각 자동 검출 |
| `whisper_sync.py` | Whisper 기반 음절 단위 박자 동기화 |
| `lyric.txt` | 산토끼 가사 (예제) |
| `make_icon.py` | 아이콘(`icon.ico`) 생성 스크립트 |
| `golden/golden.ass` | 골든 카라오케 자막 (Advanced SubStation Alpha) |
| `golden/golden_lyric.txt` | KJY 보이스 영상에 동기화된 가사 |
| `golden/golden_lyric_original.txt` | 오리지날 영상에 동기화된 가사 |
| `golden/resync_golden.py` | 다중 앵커 박자 재동기화 도구 |

## 노트

- 음원/영상 파일은 저작권 및 용량 문제로 본 저장소에 포함하지 않았습니다.
- KJY 보이스는 [MyVoice2](https://github.com/) 프로젝트로 학습된 모델로 합성된 결과물입니다.
