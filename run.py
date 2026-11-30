#!/usr/bin/env python3
import argparse
import os
import threading
from socketserver import ThreadingMixIn
from wsgiref.simple_server import WSGIRequestHandler, WSGIServer, make_server
from launchpad.app import application
from launchpad.db import initialize
from launchpad.jobs import work

class ThreadedServer(ThreadingMixIn,WSGIServer):
    daemon_threads=True

class LocalRequest(WSGIRequestHandler):
    def log_message(self,fmt,*args):
        pass  # Avoid persisting request targets, uploaded names or credential errors.

if __name__=="__main__":
    cli=argparse.ArgumentParser(description="Launchpad creator workspace")
    cli.add_argument("mode",nargs="?",choices=["app","worker","migrate"],default="app")
    cli.add_argument("--port",type=int,default=8800)
    opts=cli.parse_args(); initialize()
    if opts.mode=="worker": work()
    elif opts.mode=="app":
        with make_server("127.0.0.1",opts.port,application,server_class=ThreadedServer,handler_class=LocalRequest) as server:
            stop=threading.Event()
            background=threading.Thread(target=work,args=(stop,),daemon=True); background.start()
            print(f"Launchpad is ready at http://127.0.0.1:{server.server_port}",flush=True)
            try: server.serve_forever()
            except KeyboardInterrupt: pass
            finally: stop.set()
