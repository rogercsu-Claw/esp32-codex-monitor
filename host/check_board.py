"""Exercise the Wi-Fi path with synthetic results and simulated tap coordinates on the paired board."""
import argparse
import threading
from test_view import Synthetic
from device import Device
import bridge

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--port", required=True)
    args=parser.parse_args()
    test=Synthetic()
    test.body="界面显示测试。已生成讲义和会议纪要。\n点击结果后，左右滑动可以翻页。"+"这个测试结果来自本地，测试完毕，自动返回监控列表。"*14
    events=[]
    bridge.status=lambda **fields:events.append(fields)
    bridge.PORT=17433
    with bridge.ScreenServer(test) as server:
        threading.Thread(target=server.serve_forever,daemon=True).start()
        with Device(args.port) as dev:
            result=dev.run("""import monitor as m,network,time,sys,gc
def check_path():
 m.init_panel()
 ssid,pw,ip,key=m.config()
 w=network.WLAN(network.STA_IF)
 w.active(True)
 w.config(pm=network.WLAN.PM_NONE)
 if not w.isconnected():w.connect(ssid,pw)
 for _ in range(60):
  if w.isconnected(): break
  time.sleep_ms(200)
 print('wifi',w.isconnected())
 addr=m.discover()
 print('discovery',bool(addr))
 m.PORT=17433
 s=m.connect(addr or ip,key)
 try:
  for op in ((0,0,0),(1,112,104),(2,0,0),(3,0,0),(1,120,201),(1,116,104),(1,120,199),(0,0,0)):
   gc.collect()
   print('RAM',gc.mem_free())
   m.request(s,*op)
   time.sleep_ms(250)
 finally:s.close()
try:
 check_path()
except Exception as e:
 sys.print_exception(e)
""",timeout=40)
            print(result.decode(errors='replace'),flush=True)
        server.shutdown()
        print('Synthetic acknowledgements:',len(test.acks))
        assert test.acks==['a']
        assert len([e for e in events if e.get('screen')=='detail'])>=4
        assert any(e.get('page')==1 for e in events)
        print('Board TLS, list, detail, paging, and read acknowledgement OK')
if __name__=='__main__':
    main()
