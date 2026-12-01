import socket, time

s = socket.create_connection(("127.0.0.1", 35000), timeout=3)

def send(cmd):
    s.sendall((cmd + "\r").encode())
    time.sleep(0.5)
    print(cmd, "->", s.recv(1024))

send("ATZ")
send("ATE0")
send("0100")
send("010C")