"""서버가 떠 있는 동안 밀린 백업을 스스로 하는 일꾼."""
import pathlib
import threading
import time

import backup
import damaged


class StudioAutoBackup:
    """커리어 스튜디오 v3 서버가 떠 있는 동안 한 시간마다 보고, 백업이 밀렸으면(backup.due) 스스로 백업한다.
    연습 자리(--root 를 준 때)에서는 하지 않고, 실패해도 서버가 죽지 않게 막는다."""

    CHECK_EVERY = 3600          # 초(글 쓰는 프로그램과 같음)
    FIRST_WAIT = 60             # 띄우고 이만큼 뒤에 처음 본다

    def __init__(self, root, practice: bool = False, env=None, data_lock=None):
        self.root = pathlib.Path(root).resolve()
        self.practice = bool(practice)
        self.env = env
        self.lock = threading.Lock()
        self.data_lock = data_lock if data_lock is not None else threading.RLock()
        self.running = False

    def run_if_due(self) -> bool:
        if self.practice:
            return False
        if not self.lock.acquire(blocking=False):
            return False
        self.running = True
        try:
            # 깨진 자료를 옮기고 빈 자료로 연 동안에는 쉰다(빈 백업이 최근 자리를 채우지 않게)
            if damaged.notice(self.root) or not backup.due(self.env):
                return False
            # 수동 백업과 같은 순서로 백업 잠금 뒤 자료 잠금을 잡는다.
            with self.data_lock:
                backup.run(self.root, env=self.env)
            return True
        except Exception:
            return False
        finally:
            self.running = False
            self.lock.release()

    def loop(self, sleep=time.sleep) -> None:
        if self.practice:
            return
        sleep(self.FIRST_WAIT)
        while True:
            self.run_if_due()
            sleep(self.CHECK_EVERY)

    def start(self) -> None:
        if not self.practice:
            threading.Thread(target=self.loop, name="자동 백업", daemon=True).start()
