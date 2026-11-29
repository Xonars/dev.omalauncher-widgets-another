import subprocess,sys
subprocess.Popen([sys.executable,"-c",sys.argv[1],*sys.argv[2:]],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True)
print("ok")
