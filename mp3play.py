import pygame
import os


def play_music():
    # 1. pygame의 mixer 모듈 초기화
    pygame.mixer.init()

    # 2. 파일명 입력 받기
    filename = input("재생할 MP3 파일명을 입력하세요 (예: music.mp3): ")

    # 3. 파일 존재 여부 확인
    if os.path.exists(filename):
        try:
            # 음악 파일 로드
            pygame.mixer.music.load(filename)
            # 음악 재생
            pygame.mixer.music.play()

            print(f"'{filename}'을(를) 재생합니다. 종료하려면 Enter를 누르세요.")

            # 재생 중 프로그램이 바로 종료되지 않도록 대기
            input()
            pygame.mixer.music.stop()

        except Exception as e:
            print(f"오류가 발생했습니다: {e}")
    else:
        print("파일을 찾을 수 없습니다. 경로와 파일명을 다시 확인해주세요.")


if __name__ == "__main__":
    play_music()