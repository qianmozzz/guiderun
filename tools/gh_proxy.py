import socket, threading
OVERRIDE={("github.com",443):"140.82.112.3"}
def pipe(a,b):
    try:
        while True:
            d=a.recv(65536)
            if not d: break
            b.sendall(d)
    except Exception: pass
    try: a.close()
    except Exception: pass
    try: b.close()
    except Exception: pass
def handle(c):
    try:
        data=b""
        while b"\r\n\r\n" not in data:
            x=c.recv(4096)
            if not x: return
            data+=x
        line=data.split(b"\r\n",1)[0].decode()
        method,target,_=line.split(" ",2)
        if method!="CONNECT":
            c.sendall(b"HTTP/1.1 405 Method Not Allowed\r\n\r\n"); c.close(); return
        host,port=target.rsplit(":",1)
        ip=OVERRIDE.get((host,int(port)),host)
        up=socket.create_connection((ip,int(port)),timeout=20)
        c.sendall(b"HTTP/1.1 200 Connection Established\r\n\r\n")
        threading.Thread(target=pipe,args=(c,up),daemon=True).start()
        pipe(up,c)
    except Exception:
        try: c.close()
        except Exception: pass
s=socket.socket(); s.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
s.bind(("127.0.0.1",8899)); s.listen(64)
while True:
    try:
        conn,_=s.accept()
        threading.Thread(target=handle,args=(conn,),daemon=True).start()
    except Exception: pass
