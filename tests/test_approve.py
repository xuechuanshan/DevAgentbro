import threading
import time

import agent

events = []


def worker():
    ok = agent._request_approval("write_file", {"path": "a.txt"}, events.append, timeout=10)
    print("审批结果:", ok)


t = threading.Thread(target=worker)
t.start()
time.sleep(0.6)
print("收到事件:", events)
print("同意:", agent.approve(events[0]["token"], True))
t.join()

events.clear()
t2 = threading.Thread(target=worker)
t2.start()
time.sleep(0.4)
print("拒绝:", agent.approve(events[0]["token"], False))
t2.join()
