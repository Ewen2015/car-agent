"""pyCar Tesla 座舱：浏览器访问 http://localhost:<PORT>/ ，由本机转发指令给小车。

界面映射 Tesla Model 3/Y：
  档位 P/R/N/D、车速三档、加速/回馈功率条、电池环 + 续航、自动辅助驾驶、
  单踏板（保持模式）、哨兵模式、远光（按住亮，松手灭）、鸣笛、抬头显示。

小车地址取环境变量 CAR_URL，未设置则用下面的 DEFAULT_BOARD；端口可用第一个参数覆盖。
转发时强制绕过系统代理（环境里的 http_proxy 会把请求送到 127.0.0.1:7897，导致 502）。

用法:
    python3 control/local_ui.py                    # 默认端口 8765
    CAR_URL=http://192.168.4.1 python3 control/local_ui.py
"""
import http.server
import json
import os
import socketserver
import subprocess
import sys
import time
import urllib.parse
import urllib.request

DEFAULT_BOARD = 'http://192.168.31.243'   # 改成本车的 IP，或用 CAR_URL 环境变量
BOARD = os.environ.get('CAR_URL') or DEFAULT_BOARD
# 预览服务会通过环境变量或参数指定端口，缺省 8765
PORT = int(os.environ.get('PORT') or (sys.argv[1] if len(sys.argv) > 1 else 8765))

_opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

PAGE = """<!doctype html>
<html lang="zh"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>pyCar · 座舱</title>
<style>
:root{--bg:#050709;--panel:#0a1015;--line:#16212b;--txt:#dfe8f1;--dim:#5c6f7f;
  --cyan:#4fc3ff;--green:#2fe08a;--amber:#ffb020;--red:#ff4a5c;--ap:#3f7bff}
*{box-sizing:border-box;-webkit-tap-highlight-color:transparent}
html,body{height:100%}
body{margin:0;overflow:hidden;color:var(--txt);
  background:radial-gradient(120% 85% at 50% -15%,#0e1a24 0%,#06090c 52%,#04060a 100%);
  font-family:-apple-system,BlinkMacSystemFont,"PingFang SC",sans-serif}
.stage{height:100%;max-width:1180px;margin:0 auto;display:flex;flex-direction:column;
  padding:16px 20px 12px;gap:12px}
header{display:flex;align-items:center;justify-content:space-between;gap:14px;flex:0 0 auto}
.brand{display:flex;align-items:baseline;gap:10px}
.brand b{font-size:15px;letter-spacing:4px;font-weight:600}
.brand span{font-size:10.5px;letter-spacing:2.4px;color:var(--dim)}
.topright{display:flex;align-items:center;gap:8px}
.pill{display:flex;align-items:center;gap:7px;background:#0b1218;border:1px solid var(--line);
  border-radius:999px;padding:6px 12px;font-size:11.5px;color:#8ea3b4;letter-spacing:.6px}
.pill i{width:7px;height:7px;border-radius:50%;background:#3f4d59;display:block;transition:.25s}
.pill.on i{background:var(--green);box-shadow:0 0 9px var(--green)}
.pill.off i{background:var(--red);box-shadow:0 0 9px var(--red)}
.clock{font-variant-numeric:tabular-nums;font-size:12px;color:var(--dim);letter-spacing:1px}

.cockpit{flex:1 1 auto;min-height:0;display:grid;grid-template-columns:168px minmax(0,1fr) 216px;gap:16px}
.card{background:linear-gradient(180deg,#0b1218,#080d12);border:1px solid var(--line);
  border-radius:18px;padding:14px}
.col{display:flex;flex-direction:column;gap:12px;min-height:0}

/* 档位 */
.gear{display:flex;flex-direction:column;gap:8px;flex:1 1 auto}
.gear button{position:relative;flex:1;min-height:0;border:1px solid var(--line);background:#080d12;
  border-radius:14px;color:#435361;font-size:22px;font-weight:600;letter-spacing:2px;
  font-family:inherit;cursor:pointer;transition:.15s;display:flex;align-items:center;justify-content:center}
.gear button:hover{border-color:#26384a;color:#8ba2b4}
.gear button.on{color:#fff;background:linear-gradient(90deg,#0e2440,#0a1624);border-color:#2f68b8;
  box-shadow:inset 3px 0 0 var(--ap),0 0 22px rgba(63,123,255,.18)}
.gear button.on::after{content:'';position:absolute;right:12px;width:5px;height:5px;border-radius:50%;
  background:var(--ap);box-shadow:0 0 8px var(--ap)}
.modes{display:grid;grid-template-columns:1fr;gap:6px}
.modes button{border:1px solid var(--line);background:#080d12;color:#5c6f7f;border-radius:11px;
  padding:8px 0;font-size:11.5px;letter-spacing:2px;font-family:inherit;cursor:pointer;transition:.15s}
.modes button:hover{color:#9db2c2}
.modes button.on{color:#eaf3fb;border-color:#2b4a66;background:linear-gradient(180deg,#13202c,#0b141c)}

/* 中央 */
.cluster{display:grid;grid-template-columns:minmax(150px,300px) minmax(0,1fr);gap:18px;
  align-items:center;min-height:0}
.carwrap{position:relative;height:100%;display:flex;align-items:center;justify-content:center;min-height:0}
.car{height:min(58vh,460px);max-width:100%;overflow:visible}
.distbadge{position:absolute;top:6%;left:50%;transform:translateX(-50%);
  font-size:11px;letter-spacing:1.4px;color:#6f8ba1;font-variant-numeric:tabular-nums}
.distbadge b{color:var(--cyan);font-size:15px;font-weight:600;margin-right:3px}
.distbadge.warn b{color:var(--red)}
.speedwrap{display:flex;flex-direction:column;gap:10px;min-width:0;justify-content:center;align-items:center;text-align:center}
.drive{font-size:11px;letter-spacing:2.4px;color:var(--dim);height:14px}
.speedline{display:flex;align-items:baseline;gap:8px;justify-content:center}
.spd{font-size:clamp(56px,9.4vw,104px);font-weight:200;line-height:.9;letter-spacing:-3px;
  font-variant-numeric:tabular-nums;transition:color .3s,text-shadow .3s;color:#c9d7e4}
.spd.run{color:#fff;text-shadow:0 0 34px rgba(79,195,255,.35)}
.unit{font-size:13px;color:var(--dim);letter-spacing:2px}
.pw{position:relative;width:100%;max-width:420px;height:7px;border-radius:4px;background:#0d151c;border:1px solid #131d26;overflow:hidden}
.pw:before{content:'';position:absolute;left:50%;top:-2px;bottom:-2px;width:1px;background:#22303d}
.pw i{position:absolute;top:0;bottom:0;left:50%;width:0%;border-radius:4px;transition:width .18s,background .2s;
  background:linear-gradient(90deg,rgba(47,224,138,.6),var(--green))}
.pw.regen i{background:linear-gradient(90deg,rgba(255,176,32,.6),var(--amber))}
.pwlabel{display:flex;justify-content:space-between;width:100%;max-width:420px;font-size:9.5px;letter-spacing:1.6px;color:#3f4f5d}
.apstate{font-size:11.5px;letter-spacing:1.6px;color:var(--dim);height:16px;display:flex;align-items:center;justify-content:center;gap:7px}
.apstate.on{color:var(--ap)}
.apstate.wait{color:var(--amber)}
.apstate .lane{display:inline-flex;gap:3px}
.apstate .lane b{display:block;width:2px;height:12px;border-radius:2px;background:currentColor;opacity:.8}

/* 右侧 */
.batt{display:flex;flex-direction:column;align-items:center;gap:8px}
.ring{position:relative;width:104px;height:104px}
.ring svg{transform:rotate(-90deg);display:block}
.ring .num{position:absolute;inset:0;display:flex;flex-direction:column;align-items:center;justify-content:center}
.ring .num b{font-size:26px;font-weight:500;font-variant-numeric:tabular-nums;line-height:1}
.ring .num span{font-size:9px;letter-spacing:2px;color:var(--dim);margin-top:2px}
.rng{font-size:11px;color:#7e93a5;letter-spacing:1px}
.rng b{color:#cfdde8;font-weight:600;font-variant-numeric:tabular-nums}
.toggles{display:flex;flex-direction:column;gap:7px}
.tile{display:flex;align-items:center;gap:9px;padding:8px 10px;border-radius:11px;
  border:1px solid #131d26;background:#070c11;cursor:pointer;transition:.15s;user-select:none}
.tile:hover{border-color:#233343}
.tile i{width:8px;height:8px;border-radius:50%;background:#394754;flex:0 0 auto;transition:.2s}
.tile b{font-size:11.5px;font-weight:500;color:#8ea3b4;letter-spacing:.6px;flex:1}
.tile kbd{font-family:inherit;font-size:9.5px;color:#3f4f5d;border:1px solid #1d2833;
  border-radius:5px;padding:1px 5px}
.tile.on{border-color:#22384f;background:#0b1620}
.tile.on i{background:var(--green);box-shadow:0 0 9px var(--green)}
.tile.on b{color:#dce8f2}
.tile.ap.on{border-color:#274a86;background:#0a1426}
.tile.ap.on i{background:var(--ap);box-shadow:0 0 9px var(--ap)}
.tile.alert{border-color:#5c2630;background:#1b0d11}
.tile.alert i{background:var(--red);box-shadow:0 0 9px var(--red)}
.tile.alert b{color:#ffd6da}
.meta{margin-top:auto;font-size:10.5px;line-height:1.8;color:#4c5e6d;letter-spacing:.4px}
.meta b{color:#8ba0b1;font-weight:500;font-variant-numeric:tabular-nums}

/* 底部 */
footer{flex:0 0 auto;display:flex;align-items:center;justify-content:space-between;gap:12px}
.actions{display:flex;gap:8px}
.act{display:flex;flex-direction:column;align-items:center;gap:2px;min-width:66px;padding:8px 12px;
  border:1px solid var(--line);background:#080d12;color:#9db2c2;border-radius:12px;
  font-family:inherit;font-size:12px;cursor:pointer;transition:.12s;letter-spacing:1px}
.act small{font-size:9px;color:#42525f;letter-spacing:1px}
.act:hover{border-color:#2a3c4d;color:#dbe7f1}
.act.hot{background:linear-gradient(180deg,#123049,#0c2033);border-color:#3a7fc4;color:#eaf6ff}
.act.beam.hot{background:radial-gradient(circle at 50% 0%,#2c4a66,#0d1b27);border-color:#bfe4ff;
  box-shadow:0 0 26px rgba(191,228,255,.35)}
.act.beam.hot small{color:#9dc9e6}
/* 语音：开关 + 实时听写 */
.act.mic.listening{background:linear-gradient(180deg,#10332a,#0a1e18);border-color:#2fe08a;
  color:#dcffee;box-shadow:0 0 0 1px rgba(47,224,138,.2),0 0 22px rgba(47,224,138,.22)}
.act.mic.listening small{color:#78e0ae}
#voicebar{position:fixed;left:50%;top:60px;transform:translateX(-50%) translateY(-8px);
  display:flex;align-items:flex-start;gap:9px;max-width:min(600px,90vw);
  padding:9px 16px 9px 13px;border-radius:14px;background:rgba(8,15,21,.96);
  border:1px solid #1d3442;color:#b6d2e4;font-size:12.5px;letter-spacing:.4px;
  line-height:1.5;text-align:left;opacity:0;pointer-events:none;
  transition:opacity .2s,transform .2s;z-index:40;
  box-shadow:0 10px 30px rgba(0,0,0,.45)}
#voicebar.on{opacity:1;transform:translateX(-50%) translateY(0)}
#voicebar i{width:8px;height:8px;margin-top:5px;border-radius:50%;background:#2fe08a;flex:0 0 auto;
  animation:vpulse 1.1s ease-in-out infinite}
#voicebar.err{background:rgba(38,12,17,.97);border-color:#7a2b38;color:#ffd2d8}
#voicebar.err i{background:#ff4a5c;animation:none}
@keyframes vpulse{0%,100%{opacity:.25;transform:scale(.82)}50%{opacity:1;transform:scale(1.12)}}
body.hudon #voicebar{display:none}
.keys{font-size:10px;color:#42525f;letter-spacing:1px;text-align:right;line-height:1.9}
.keys b{color:#7e93a5;font-weight:600}
body.alert{animation:alarm .42s ease-in-out 3}
@keyframes alarm{0%,100%{box-shadow:inset 0 0 0 0 rgba(255,60,80,0)}50%{box-shadow:inset 0 0 150px 26px rgba(255,60,80,.5)}}
.toast{position:fixed;left:50%;bottom:86px;transform:translate(-50%,14px);opacity:0;
  background:#0d1720;border:1px solid #23384c;border-radius:12px;padding:9px 16px;
  font-size:12px;color:#cfe3f2;letter-spacing:1px;transition:.25s;pointer-events:none;z-index:60}
.toast.on{opacity:1;transform:translate(-50%,0)}
.toast.err{border-color:#5c2430;color:#ffb3bb}

/* 抬头显示 */
body.hudon .stage{opacity:.05;pointer-events:none;transition:opacity .35s}
#hud{position:fixed;inset:0;z-index:50;display:none;overflow:hidden;cursor:pointer;
  background:radial-gradient(120% 90% at 50% 28%,rgba(8,16,24,.9),rgba(2,5,8,.985))}
#hud.on{display:block}
#hud .horizon{position:absolute;left:0;right:0;top:62%;height:1px;
  background:linear-gradient(90deg,transparent,rgba(120,190,235,.3),transparent)}
#hud .glass{position:absolute;inset:0;pointer-events:none;
  background:linear-gradient(112deg,rgba(255,255,255,.055) 0%,rgba(255,255,255,0) 34%,
  rgba(255,255,255,.03) 62%,rgba(255,255,255,0) 100%)}
#hud .scan{position:absolute;inset:0;opacity:.16;
  background:repeating-linear-gradient(180deg,rgba(140,200,240,.22) 0 1px,transparent 1px 4px)}
#hud .proj{position:absolute;left:50%;top:34%;transform:translateX(-50%) perspective(1000px) rotateX(11deg);
  text-align:center;color:#d6f0ff;font-variant-numeric:tabular-nums}
#hud .hudspeed{position:relative;display:flex;align-items:baseline;justify-content:center;gap:10px}
#hud .hudghost{position:absolute;left:0;right:0;top:92%;font-size:clamp(90px,17vw,190px);
  font-weight:100;line-height:.86;letter-spacing:-8px;opacity:.075;filter:blur(2.5px);
  transform:scaleY(-.5);transform-origin:top;pointer-events:none;color:#9ed7ff}
#hud .hudspeed b{font-size:clamp(90px,17vw,190px);font-weight:100;line-height:.86;letter-spacing:-8px;
  text-shadow:0 0 26px rgba(120,205,255,.55),0 0 90px rgba(70,150,255,.28)}
#hud .hudspeed span{font-size:14px;letter-spacing:4px;color:#7fb6d8}
#hud .hudrow{display:flex;align-items:center;justify-content:center;gap:26px;margin-top:8px;
  font-size:12px;letter-spacing:3px;color:#8fc4e2;text-shadow:0 0 14px rgba(90,180,255,.4)}
#hud .hudgear{font-size:26px;letter-spacing:10px;color:#b7e0fa;margin-bottom:8px;
  text-shadow:0 0 22px rgba(90,180,255,.6)}
#hud .hudap{margin-top:14px;font-size:12px;letter-spacing:5px;color:#6f9fc4;opacity:0;transition:.3s}
#hud .hudap.on{opacity:1;color:#6ea8ff;text-shadow:0 0 18px rgba(70,120,255,.7)}
#hud .hudap.wait{opacity:1;color:#ffcf7a;text-shadow:0 0 18px rgba(255,170,40,.6)}
#hud .beamflag{margin-top:10px;font-size:11px;letter-spacing:4px;color:#dff2ff;opacity:0;transition:.2s}
#hud .beamflag.on{opacity:1;text-shadow:0 0 22px #bfe4ff}

@media (max-width:880px){
  body{overflow:hidden}
  .stage{padding:12px 14px 10px;gap:9px}
  .cockpit{grid-template-columns:1fr;grid-template-rows:auto minmax(0,1fr) auto;gap:10px}
  .col.left{flex-direction:row;gap:8px}
  .gear{flex-direction:row;gap:6px}
  .gear button{flex:1;min-height:42px;font-size:17px;border-radius:11px;letter-spacing:1px}
  .gear button.on::after{display:none}
  .modes{grid-template-columns:repeat(3,1fr);gap:6px;flex:0 0 auto;width:44%}
  .modes button{padding:0;font-size:10.5px;letter-spacing:1px;border-radius:10px}
  .cluster{grid-template-columns:1fr;grid-template-rows:minmax(0,1fr) auto;gap:4px;justify-items:center}
  .carwrap{width:100%;height:100%;min-height:0}
  .car{height:100%;width:100%;max-height:none;max-width:100%}
  .distbadge{top:2%;font-size:10.5px}
  .distbadge b{font-size:14px}
  .spd{font-size:clamp(54px,17vw,132px);letter-spacing:-3px}
  .unit{font-size:11px;letter-spacing:1px}
  .speedwrap{gap:7px;width:100%;align-items:stretch}
  .pw,.pwlabel{max-width:none}
  .speedline{justify-content:center}
  .apstate{justify-content:center;font-size:10px;letter-spacing:1px;height:14px}
  .drive{font-size:10px;letter-spacing:1.6px;height:12px;text-align:center}
  .col.right{flex-direction:row;gap:8px;align-items:stretch}
  .card{border-radius:14px}
  .card.batt{flex:0 0 auto;flex-direction:row;gap:10px;padding:8px 12px;align-items:center}
  .ring{width:58px;height:58px;flex:0 0 auto}
  .ring svg{width:58px;height:58px}
  .ring .num b{font-size:16px}
  .ring .num span{display:none}
  .rng{font-size:10px;white-space:nowrap}
  .card.toggles{flex:1 1 auto;flex-direction:row;gap:6px;padding:8px;min-width:0}
  .tile{flex:1 1 0;flex-direction:column;gap:3px;padding:6px 3px;text-align:center;min-width:0}
  .tile b{font-size:9.5px;letter-spacing:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;flex:0 0 auto}
  .tile kbd{display:none}
  .card.meta{display:none}
  footer{flex-direction:column;align-items:stretch;gap:8px}
  .actions{justify-content:center}
  .keys{display:none}
  .toast{bottom:74px}
  #voicebar{top:52px;max-width:94vw;font-size:11.5px}
  .actions{flex-wrap:wrap;gap:6px}
  .act{min-width:0;flex:1 1 0;padding:8px 4px}
}
</style></head><body>
<div class="stage">
  <header>
    <div class="brand"><b>pyCar</b><span>COCKPIT</span></div>
    <div class="topright">
      <div class="pill" id="link"><i></i><span id="linktxt">连接中</span></div>
      <div class="pill" id="aplink"><i></i><span id="aplinktxt">手动</span></div>
      <div class="clock" id="clock">--:--</div>
    </div>
  </header>

  <div class="cockpit">
    <div class="col left">
      <div class="gear" id="gear">
        <button data-g="P">P</button>
        <button data-g="R">R</button>
        <button data-g="N">N</button>
        <button data-g="D" class="on">D</button>
      </div>
      <div class="modes" id="modes">
        <button data-v="1">舒适</button>
        <button data-v="2" class="on">标准</button>
        <button data-v="3">极速</button>
      </div>
    </div>

    <div class="cluster">
      <div class="carwrap">
        <div class="distbadge" id="distbadge"><b>--</b>CM</div>
        <svg class="car" viewBox="0 0 240 340" aria-label="小车">
          <defs>
            <linearGradient id="bodyG" x1="0" y1="0" x2="1" y2="1">
              <stop offset="0" stop-color="#1c2c39"/><stop offset=".55" stop-color="#101a24"/>
              <stop offset="1" stop-color="#0a1117"/>
            </linearGradient>
            <radialGradient id="beamG">
              <stop offset="0" stop-color="#d7efff" stop-opacity=".5"/>
              <stop offset="1" stop-color="#d7efff" stop-opacity="0"/>
            </radialGradient>
          </defs>
          <g id="beams" opacity="0">
            <path d="M86 76 L28 2 L120 34 Z" fill="url(#beamG)"/>
            <path d="M154 76 L212 2 L120 34 Z" fill="url(#beamG)"/>
          </g>
          <g id="radar" fill="none" stroke="#4fc3ff" stroke-width="1.6" stroke-linecap="round">
            <path id="a1" d="M54 72 Q120 -16 186 72" opacity=".12"/>
            <path id="a2" d="M72 78 Q120 14 168 78" opacity=".12"/>
            <path id="a3" d="M90 84 Q120 44 150 84" opacity=".12"/>
          </g>
          <ellipse cx="120" cy="300" rx="70" ry="11" fill="#000" opacity=".55"/>
          <rect x="58" y="64" width="124" height="240" rx="50" fill="url(#bodyG)" stroke="#23323f" stroke-width="1.4"/>
          <path d="M74 124 Q120 102 166 124 L159 150 Q120 136 81 150 Z" fill="#081016" opacity=".92"/>
          <path d="M80 230 Q120 244 160 230 L164 252 Q120 266 76 252 Z" fill="#081016" opacity=".65"/>
          <rect x="76" y="70" width="19" height="7" rx="3.5" fill="#bfe4ff" opacity=".92"/>
          <rect x="145" y="70" width="19" height="7" rx="3.5" fill="#bfe4ff" opacity=".92"/>
          <g id="brake" opacity="0"><rect x="84" y="288" width="72" height="6" rx="3" fill="#ff3b4e"/></g>
          <g fill="#1f2d38">
            <rect x="41" y="106" width="16" height="46" rx="7"/>
            <rect x="183" y="106" width="16" height="46" rx="7"/>
            <rect x="41" y="220" width="16" height="46" rx="7"/>
            <rect x="183" y="220" width="16" height="46" rx="7"/>
          </g>
          <g id="sensors" fill="#2c3b47">
            <circle cx="88" cy="94" r="3.1"/><circle cx="104" cy="94" r="3.1"/>
            <circle cx="120" cy="94" r="3.1"/><circle cx="136" cy="94" r="3.1"/>
            <circle cx="152" cy="94" r="3.1"/>
          </g>
        </svg>
      </div>

      <div class="speedwrap">
        <div class="drive" id="drive">驻车</div>
        <div class="speedline"><span class="spd" id="spd">0</span><span class="unit">CM/S</span></div>
        <div class="pw" id="pw"><i id="pwi"></i></div>
        <div class="pwlabel"><span>回馈</span><span>加速</span></div>
        <div class="apstate" id="apstate"><span class="lane"><b></b><b></b></span><span id="aptxt">手动驾驶</span></div>
      </div>
    </div>

    <div class="col right">
      <div class="card batt">
        <div class="ring">
          <svg width="104" height="104" viewBox="0 0 104 104">
            <circle cx="52" cy="52" r="45" fill="none" stroke="#111c25" stroke-width="7"/>
            <circle id="ringbar" cx="52" cy="52" r="45" fill="none" stroke="#2fe08a" stroke-width="7"
              stroke-linecap="round" stroke-dasharray="282.7" stroke-dashoffset="0" style="transition:.5s"/>
          </svg>
          <div class="num"><b id="pct">--</b><span>BATTERY</span></div>
        </div>
        <div class="rng">续航 ≈ <b id="rng">--</b> m</div>
      </div>

      <div class="card toggles">
        <div class="tile ap on" data-t="autopilot"><i></i><b>自动辅助驾驶</b><kbd>P</kbd></div>
        <div class="tile on" data-t="onepedal"><i></i><b>单踏板保持</b><kbd>O</kbd></div>
        <div class="tile" data-t="sentry"><i></i><b>哨兵模式</b><kbd>G</kbd></div>
      </div>

      <div class="card toggles">
        <div class="tile" data-t="cliff"><i></i><b>桌边保护</b><kbd>C</kbd></div>
        <div class="tile" data-t="ir"><i></i><b>红外急停</b><kbd>I</kbd></div>
        <div class="tile" data-t="line"><i></i><b>巡线行驶</b><kbd>T</kbd></div>
      </div>

      <div class="card meta" id="meta">正在读取车辆状态…</div>
    </div>
  </div>

  <footer>
    <div class="actions">
      <button class="act beam" id="btnbeam">远光<small>按住 F</small></button>
      <button class="act" id="btnhorn">鸣笛<small>J</small></button>
      <button class="act" id="btnlight">车灯<small>L</small></button>
      <button class="act" id="btnhud">抬头显示<small>H</small></button>
      <button class="act" id="btnuturn">掉头<small>U</small></button>
      <button class="act mic" id="btnvoice">语音<small>麦克风</small></button>
    </div>
    <div class="keys">
      <b>W/S</b> 前进后退　<b>A/D</b> 转向　<b>Q/E</b> 斜向　<b>空格</b> 制动　<b>F</b> 远光<br>
      <b>P</b> 辅助驾驶　<b>O</b> 单踏板　<b>G</b> 哨兵　<b>1/2/3</b> 车速　<b>H</b> 抬头<br>
      <b>C</b> 桌边保护　<b>I</b> 红外急停　<b>T</b> 巡线行驶<br>
      <b>V</b> 语音开关　语音指令：前进 / 停 / 左转 / 开灯 / 远光 / 鸣笛 / 辅助驾驶
    </div>
  </footer>
</div>

<div id="voicebar"><i></i><span id="voicebarText">正在听…</span></div>
<div class="toast" id="toast"></div>

<div id="hud">
  <div class="glass"></div>
  <div class="scan"></div>
  <div class="horizon"></div>
  <div class="proj">
    <div class="hudgear" id="hudgear">D</div>
    <div class="hudspeed"><b id="hudspd">0</b><span>CM/S</span><div class="hudghost" id="hudghost">0</div></div>
    <div class="hudrow">
      <span id="hudbatt">--%</span>
      <span id="huddist">-- CM</span>
      <span id="hudmode">标准</span>
    </div>
    <div class="hudap" id="hudap">AUTOPILOT</div>
    <div class="beamflag" id="hudbeam">HIGH BEAM</div>
  </div>
</div>

<script>
var $ = function(id){ return document.getElementById(id); };
var spdEl=$('spd'), pwi=$('pwi'), pwEl=$('pw'), link=$('link'), linktxt=$('linktxt');
var aplink=$('aplink'), aplinktxt=$('aplinktxt');
var toastEl=$('toast'), toastTimer=null;

var NAME={f:'前进',b:'后退',l:'左转',r:'右转',fl:'左前',fr:'右前',on:'车灯开',off:'车灯关',
          none:'停止',stop:'制动',horn:'鸣笛',hb:'远光灯',hboff:'远光关'};
var GEARNAME={P:'驻车',R:'倒车',N:'空挡',D:'行驶'};
var MODENAME={1:'舒适',2:'标准',3:'极速'};

/* ===== 指令队列：同一时刻只有一个请求在飞，松手的「停」不会被旧指令盖掉 ===== */
var want=null, busy=false;
function pump(){
  if(busy||want===null) return;
  var c=want; want=null; busy=true;
  fetch('/m/'+c,{cache:'no-store'}).then(function(r){return r.json();}).then(function(d){
    busy=false;
    if(!d.ok){ toast(d.msg||'连不上小车',true); }
    else if(d.msg.indexOf('障碍')>=0||d.msg.indexOf('等待')>=0){ toast(d.msg,true); if(d.msg.indexOf('障碍')>=0) sirenOnce(); }
    else if(NAME[c] && d.msg!==NAME[c] && d.msg!=='回馈滑行' && d.msg!=='停止'){ toast(d.msg); }
    pump();
  }).catch(function(){ busy=false; link.className='pill off'; linktxt.textContent='离线'; pump(); });
}
function command(c){ want=c; pump(); }

/* 远光单独一条通道：它不能挤掉正在按住的行车指令 */
var hbBusy=false, hbWant=null;
function hbPump(){
  if(hbBusy||hbWant===null) return;
  var c=hbWant; hbWant=null; hbBusy=true;
  fetch('/m/'+c,{cache:'no-store'}).then(function(){ hbBusy=false; hbPump(); })
    .catch(function(){ hbBusy=false; hbPump(); });
}
function hbSend(c){ hbWant=c; hbPump(); }

function toast(msg,err){
  toastEl.textContent=msg;
  toastEl.className='toast on'+(err?' err':'');
  clearTimeout(toastTimer);
  toastTimer=setTimeout(function(){ toastEl.className='toast'+(err?' err':''); },2200);
}

/* ===== 键盘 ===== */
var KEYMAP={w:'f',arrowup:'f',s:'b',arrowdown:'b',a:'l',arrowleft:'l',d:'r',arrowright:'r',
            q:'fl',e:'fr',' ':'stop',x:'stop'};
var held=null, keepTimer=null, beamHeld=false;

function press(c,fromVoice){
  if(!c) return;
  if(uturnBusy){ uturnBusy=false; $('btnuturn').classList.remove('hot'); }   /* 按别的键 = 接管掉头 */
  audioInit();
  if(!fromVoice) voiceDrive=false;   // 键盘接管语音油门
  if(held===c) return;
  held=c;
  command(c);
  clearInterval(keepTimer);
  // 心跳：板子 1200ms 收不到新指令会自动停车，所以每 500ms 续一次
  keepTimer=setInterval(function(){ if(held) command(held); },500);
}
function release(){
  voiceDrive=false;
  if(!held) return;
  held=null; clearInterval(keepTimer);
  command('none');
}

/* ===== 掉头：原地转 180° =====
   在板子上做（/u）：坦克转向，两侧反向转，各自轮子走过的弧长 = π·(轮距/2)。
   没有陀螺仪，就靠码盘里程闭环 —— 板子 20ms 一圈，不受网络延迟影响；
   走够里程或超时自己停，页面关掉也不会一直转。按别的键（发 /m/…）立刻接管。 */
var uturnBusy=false;
function uturn(){
  if(uturnBusy){ uturnBusy=false; command('stop'); $('btnuturn').classList.remove('hot'); toast('掉头已取消'); return; }
  audioInit();
  fetch('/u',{cache:'no-store'}).then(function(r){return r.json();}).then(function(d){
    if(!d.ok){ toast(d.msg||'连不上小车',true); return; }
    uturnBusy=true;
    $('btnuturn').classList.add('hot');
    toast('掉头中…再点一次可取消');
  }).catch(function(){ toast('连不上小车',true); });
}

function setBeam(on){
  if(beamHeld===on) return;
  beamHeld=on;
  hbSend(on?'hb':'hboff');
  $('btnbeam').classList.toggle('hot',on);
  $('hudbeam').classList.toggle('on',on);
}

document.addEventListener('keydown',function(e){
  var k=e.key.toLowerCase();
  if(e.repeat) return;
  if(KEYMAP[k]!==undefined){ e.preventDefault(); press(KEYMAP[k]); return; }
  if(k==='f'){ e.preventDefault(); setBeam(true); return; }
  if(k==='j'){ e.preventDefault(); command('horn'); return; }
  if(k==='l'){ e.preventDefault(); command('on'); return; }
  if(k==='k'){ e.preventDefault(); command('off'); return; }
  if(k==='h'){ e.preventDefault(); toggleHud(); return; }
  if(k==='v'){ e.preventDefault(); voiceToggle(); return; }
  if(k==='u'){ e.preventDefault(); uturn(); return; }
  if(k==='p'){ e.preventDefault(); toggle('autopilot'); return; }
  if(k==='o'){ e.preventDefault(); toggle('onepedal'); return; }
  if(k==='g'){ e.preventDefault(); toggle('sentry'); return; }
  if(k==='c'){ e.preventDefault(); toggle('cliff'); return; }
  if(k==='i'){ e.preventDefault(); toggle('ir'); return; }
  if(k==='t'){ e.preventDefault(); toggle('line'); return; }
  if(k==='1'||k==='2'||k==='3'){ e.preventDefault(); setMode(parseInt(k,10)); return; }
});
document.addEventListener('keyup',function(e){
  var k=e.key.toLowerCase();
  if(KEYMAP[k]!==undefined){ e.preventDefault(); if(KEYMAP[k]===held) release(); }
  else if(k==='f'){ e.preventDefault(); setBeam(false); }
});
window.addEventListener('blur',function(){ release(); setBeam(false); });

/* ===== 语音控制 =====
   麦克风在本地进程里（control/voice_daemon.py + Vosk 离线中文模型），
   识别出的句子通过主循环轮询 /voice/events 取回来，再交给 parseVoice()。
   不依赖浏览器的 Web Speech：内嵌浏览器拿不到麦克风，而且它要靠 Google 的识别服务。
   安全：语音油门有一条 10 秒租约，10 秒内没有新的行驶指令就自动松油门。 */
var voiceWanted=false, voiceErr=false, voicePollTimer=null, voiceReadyShown=false, voiceGraceUntil=0;
var voiceDrive=false, voiceLeaseUntil=0, voiceLeaseTimer=null, beamPulseTimer=null;
var VOICE_LEASE_MS=10000;

function voiceSay(text,err){
  var bar=$('voicebar');
  $('voicebarText').textContent=text;
  bar.classList.toggle('err',!!err);
}
function voiceUI(on){
  $('btnvoice').classList.toggle('listening',on);
  $('btnvoice').querySelector('small').textContent = on?'倾听中':'麦克风';
  $('voicebar').classList.toggle('on',on);
}

function vnorm(t){
  var s=(t||'').toLowerCase().replace(/[\s，。、！？,.!?；;：:"'“”‘’…]/g,'');
  // 中文模型常把「关」识别成「关于」（同音词），起头的“关于”当“关闭”处理
  return s.replace(/^关于/,'关闭');
}

/* 把一句话解析成动作；单独抽出来，方便不开麦测试 */
function parseVoice(text){
  var t=vnorm(text);
  if(!t) return null;
  var has=function(){ for(var i=0;i<arguments.length;i++){ if(t.indexOf(arguments[i])>=0) return true; } return false; };
  var off=function(){ return has('关','关闭','关掉','退出','停止'); };

  if(has('关闭语音','关闭麦克风','关掉语音')) return {a:'voicoff'};
  if(has('停','刹车','制动','急停','stop','别动')) return {a:'stop'};
  if(has('松手','松开','滑行')) return {a:'coast'};
  if(has('掉头','调头','转身')) return {a:'uturn'};
  if(has('关远光','远光关','关闭远光','关掉远光')) return {a:'beam',on:false};
  if(has('远光','远光灯')) return {a:'beam',on:true};
  if(has('鸣笛','喇叭')) return {a:'horn'};
  if(has('车灯','灯光','大灯','灯')){
    if(has('关','灭')) return {a:'light',on:false};
    if(has('开','亮')) return {a:'light',on:true};
  }
  if(has('辅助驾驶','自动驾驶')) return {a:'toggle',name:'autopilot',on:!off()};
  if(has('单踏板')) return {a:'toggle',name:'onepedal',on:!off()};
  if(has('哨兵')) return {a:'toggle',name:'sentry',on:!off()};
  if(has('抬头','hud')) return {a:'hud',on:!off()};
  if(has('驻车')) return {a:'gear',g:'P'};
  if(has('空挡','空档')) return {a:'gear',g:'N'};
  if(has('倒挡','倒档')) return {a:'gear',g:'R'};
  if(has('前进挡','前进档')) return {a:'gear',g:'D'};
  if(has('舒适')) return {a:'mode',m:1};
  if(has('极速','运动模式')) return {a:'mode',m:3};
  if(has('标准')) return {a:'mode',m:2};
  if(has('左前')) return {a:'drive',c:'fl'};
  if(has('右前')) return {a:'drive',c:'fr'};
  if(has('后退','倒车','往后','向后','退后')) return {a:'drive',c:'b'};
  if(has('左转','向左','左拐','左')) return {a:'drive',c:'l'};
  if(has('右转','向右','右拐','右')) return {a:'drive',c:'r'};
  if(has('前进','往前','向前','直行','走','forward','go')) return {a:'drive',c:'f'};
  return null;
}

function voiceDriveTo(c){
  voiceDrive=true;
  voiceLeaseUntil=Date.now()+VOICE_LEASE_MS;
  if(!voiceLeaseTimer) voiceLeaseTimer=setInterval(function(){
    if(voiceDrive && Date.now()>voiceLeaseUntil){
      voiceDrive=false; release(); toast('语音超时，已松油门');
    }
  },500);
  press(c,true);
}

function setToggleTo(name,on){
  var el=document.querySelector('.tile[data-t="'+name+'"]');
  if(!el) return;
  if(el.classList.contains('on')===on){ toast('语音：已经是'+(on?'开启':'关闭')+'状态'); return; }
  toggle(name);
}
function setHud(on){ if(hudOn!==on) toggleHud(); }

function handleVoice(text){
  var cmd=parseVoice(text);
  if(!cmd) return;
  if(cmd.a==='voicoff'){ voiceStop('语音已关闭'); }
  else if(cmd.a==='stop'){ voiceDrive=false; release(); command('stop'); toast('语音：制动'); }
  else if(cmd.a==='coast'){ voiceDrive=false; release(); toast('语音：滑行'); }
  else if(cmd.a==='uturn'){ uturn(); toast('语音：掉头'); }
  else if(cmd.a==='drive'){ voiceDriveTo(cmd.c); toast('语音：'+NAME[cmd.c]); }
  else if(cmd.a==='beam'){
    if(cmd.on){
      setBeam(true);
      clearTimeout(beamPulseTimer);
      beamPulseTimer=setTimeout(function(){ setBeam(false); },3000);
      toast('语音：远光 3 秒');
    } else { setBeam(false); toast('语音：远光关'); }
  }
  else if(cmd.a==='horn'){ audioInit(); command('horn'); toast('语音：鸣笛'); }
  else if(cmd.a==='light'){
    command(cmd.on?'on':'off');
    $('btnlight').classList.toggle('hot',cmd.on);
    toast(cmd.on?'语音：车灯开':'语音：车灯关');
  }
  else if(cmd.a==='toggle'){ setToggleTo(cmd.name,cmd.on); }
  else if(cmd.a==='gear'){ setGear(cmd.g); toast('语音：'+GEARNAME[cmd.g]+'挡'); }
  else if(cmd.a==='mode'){ setMode(cmd.m); }
  else if(cmd.a==='hud'){ setHud(cmd.on); toast('语音：抬头显示'+(cmd.on?'开':'关')); }
}

function voiceStart(){
  voiceErr=false; voiceReadyShown=false;
  fetch('/voice/start',{cache:'no-store'}).then(function(r){return r.json();}).then(function(d){
    if(!d.ok){ toast(d.msg||'语音启动失败',true); return; }
    voiceWanted=true;
    voiceGraceUntil=Date.now()+15000;   /* 终端里起守护进程要几秒，这段时间别报"已停止" */
    voiceUI(true);
    voiceSay('正在启动麦克风…');
    voicePoll();
  }).catch(function(){ toast('连不上本地控制服务',true); });
}
function voiceStop(msg){
  voiceWanted=false; voiceGraceUntil=0;
  clearTimeout(voicePollTimer); voicePollTimer=null;
  if(voiceDrive){ voiceDrive=false; release(); }
  voiceUI(false);
  fetch('/voice/stop',{cache:'no-store'}).catch(function(){});
  if(msg){
    voiceErr=true;
    voiceSay(msg,true); $('voicebar').classList.add('on'); toast(msg,true);
    setTimeout(function(){ if(!voiceWanted) $('voicebar').classList.remove('on'); },8000);
  }
}
function voicePoll(){
  if(!voiceWanted) return;
  fetch('/voice/events',{cache:'no-store'}).then(function(r){return r.json();}).then(function(d){
    if(!d.alive){
      if(Date.now()<voiceGraceUntil){ voicePollTimer=setTimeout(voicePoll,400); return; }
      voiceStop('语音识别已停止：'+(d.err||'麦克风不可用'));
      return;
    }
    voiceGraceUntil=0;
    if(!voiceReadyShown){
      if(d.hint){ voiceSay(d.hint); voicePollTimer=setTimeout(voicePoll,600); return; }
      voiceReadyShown=true; voiceSay('正在听… 说「前进」「停」');
    }
    (d.texts||[]).forEach(function(t){ voiceSay('🎤 '+t); handleVoice(t); });
    if(voiceWanted) voicePollTimer=setTimeout(voicePoll,280);
  }).catch(function(){ if(voiceWanted) voicePollTimer=setTimeout(voicePoll,700); });
}
function voiceToggle(){ if(voiceWanted) voiceStop(); else voiceStart(); }

$('btnvoice').addEventListener('click',voiceToggle);

/* ===== 报警：板子没有蜂鸣器，声音和红闪都由电脑这边发出 ===== */
var ac=null,lastSiren=0,prevAlert=0;
function audioInit(){
  try{
    if(!ac) ac=new (window.AudioContext||window.webkitAudioContext)();
    if(ac&&ac.state==='suspended') ac.resume();
  }catch(e){ ac=null; }
}
function siren(){
  audioInit(); if(!ac) return;
  var t=ac.currentTime;
  for(var i=0;i<3;i++){
    var o=ac.createOscillator(), g=ac.createGain();
    o.type='square';
    o.frequency.setValueAtTime(900,t+i*0.42);
    o.frequency.setValueAtTime(640,t+i*0.42+0.21);
    g.gain.setValueAtTime(0.0001,t+i*0.42);
    g.gain.exponentialRampToValueAtTime(0.14,t+i*0.42+0.02);
    g.gain.exponentialRampToValueAtTime(0.0001,t+i*0.42+0.4);
    o.connect(g); g.connect(ac.destination);
    o.start(t+i*0.42); o.stop(t+i*0.42+0.42);
  }
  document.body.classList.add('alert');
  setTimeout(function(){ document.body.classList.remove('alert'); },1400);
}
function sirenOnce(){
  var n=Date.now();
  if(n-lastSiren<2500) return;
  lastSiren=n; siren();
}

/* ===== 抬头显示 ===== */
var hudOn=false;
function toggleHud(){
  hudOn=!hudOn;
  $('hud').classList.toggle('on',hudOn);
  document.body.classList.toggle('hudon',hudOn);
  $('btnhud').classList.toggle('hot',hudOn);
  if(hudOn) toast('抬头显示：按 H 或点按风挡退出');
}
$('hud').addEventListener('click',function(){ if(hudOn) toggleHud(); });

/* ===== 控件联动 ===== */
function toggle(name){
  var el=document.querySelector('.tile[data-t="'+name+'"]');
  var on=!el.classList.contains('on');
  fetch('/t/'+name+'/'+(on?1:0),{cache:'no-store'}).then(function(r){return r.json();})
    .then(function(d){
      if(!d.ok){ toast(d.msg||'连不上小车',true); return; }
      el.classList.toggle('on',on);
      if(name==='line') lineBusy=on;   // 手动关掉不算「丢线结束」
      if(on && name==='line') toast('巡线已开：把车头放到线上');
      else if(on && name==='cliff') toast('桌边保护已开：地面浅色时生效');
      else toast(d.msg);
    }).catch(function(){ toast('连不上小车',true); });
}
function setMode(m){
  fetch('/v/'+m,{cache:'no-store'}).then(function(r){return r.json();})
    .then(function(d){
      document.querySelectorAll('#modes button').forEach(function(b){
        b.classList.toggle('on', parseInt(b.dataset.v,10)===m);
      });
      toast(d.msg||'');
    }).catch(function(){ toast('连不上小车',true); });
}
function setGear(g){
  fetch('/g/'+g,{cache:'no-store'}).then(function(r){return r.json();})
    .then(function(d){ toast(d.msg||''); }).catch(function(){ toast('连不上小车',true); });
}

document.querySelectorAll('#gear button').forEach(function(b){
  b.addEventListener('click',function(){ setGear(b.dataset.g); });
});
document.querySelectorAll('#modes button').forEach(function(b){
  b.addEventListener('click',function(){ setMode(parseInt(b.dataset.v,10)); });
});
document.querySelectorAll('.tile').forEach(function(b){
  b.addEventListener('click',function(){ toggle(b.dataset.t); });
});
$('btnhorn').addEventListener('click',function(){ audioInit(); command('horn'); });
$('btnlight').addEventListener('click',function(){
  var on=$('btnlight').classList.toggle('hot');
  command(on?'on':'off');
  toast(on?'车灯开':'车灯关');
});
$('btnhud').addEventListener('click',toggleHud);
$('btnuturn').addEventListener('click',uturn);
$('btnbeam').addEventListener('mousedown',function(){ setBeam(true); });
$('btnbeam').addEventListener('mouseup',function(){ setBeam(false); });
$('btnbeam').addEventListener('mouseleave',function(){ setBeam(false); });
$('btnbeam').addEventListener('touchstart',function(e){ e.preventDefault(); setBeam(true); },{passive:false});
$('btnbeam').addEventListener('touchend',function(e){ e.preventDefault(); setBeam(false); },{passive:false});

/* ===== 状态轮询 ===== */
var S={}, prevSpeed=0, prevDuty=0, prevCliff=false, lineBusy=false;
var RING=282.7;

function setOnline(ok){
  link.className='pill '+(ok?'on':'off');
  linktxt.textContent=ok?'在线':'离线';
}

function render(d){
  S=d;
  if(uturnBusy && !d.uturn){
    uturnBusy=false; $('btnuturn').classList.remove('hot'); toast('掉头完成');
  }
  // 车速
  var v=d.speed||0;
  spdEl.textContent=v;
  spdEl.className=v>3?'spd run':'spd';
  $('hudspd').textContent=v;
  $('hudghost').textContent=v;

  // 功率条：占空比占满，减速/回馈时变成琥珀色
  var duty=d.duty||0, tgt=d.target||0;
  var regen = tgt < duty;
  var w = Math.max(0, Math.min(100, duty/1023*100));
  pwi.style.width = (w/2)+'%';            // 中线在 50%，一半是最大
  pwi.style.left = regen ? (50-w/2)+'%' : '50%';
  pwEl.classList.toggle('regen', regen);

  // 档位 / 车速档
  document.querySelectorAll('#gear button').forEach(function(b){
    b.classList.toggle('on', b.dataset.g===d.gear);
  });
  document.querySelectorAll('#modes button').forEach(function(b){
    b.classList.toggle('on', parseInt(b.dataset.v,10)===d.mode);
  });
  $('drive').textContent = (GEARNAME[d.gear]||'驻车') + ' · ' + (MODENAME[d.mode]||'标准');

  // 自动辅助驾驶状态
  var ap=!!d.au, wait=!!d.wait;
  aplink.className='pill '+(ap?'on':'');
  aplinktxt.textContent = wait?'避障等待':(ap?'辅助驾驶':'手动');
  var apst=$('apstate');
  apst.className='apstate'+(wait?' wait':(ap?' on':''));
  $('aptxt').textContent = wait?'自动辅助驾驶 · 等待让行':(ap?'自动辅助驾驶已激活':'手动驾驶');
  var hudap=$('hudap');
  hudap.className='hudap'+(wait?' wait':(ap?' on':''));
  hudap.textContent = wait?'AUTOPILOT · HOLD':'AUTOPILOT';

  // 电池环
  var pct=d.batt;
  if(pct===undefined){ pct=0; }
  var col = pct>50?'#2fe08a':(pct>20?'#ffb020':'#ff4a5c');
  $('ringbar').style.stroke=col;
  $('ringbar').style.strokeDashoffset = RING*(1-Math.max(0,Math.min(100,pct))/100);
  $('pct').textContent = pct;
  $('rng').textContent = d.range>0 ? d.range : '--';
  $('hudbatt').textContent = pct+'%';

  // 距离 / 雷达
  var dist=d.dist||0;
  var badge=$('distbadge');
  $('huddist').textContent = dist>0 ? dist+' CM' : '前方开阔';
  if(dist>0){
    badge.innerHTML='<b>'+dist+'</b>CM';
    badge.classList.toggle('warn', dist<25);
    var near=Math.max(0,Math.min(1,(140-dist)/140));
    $('a1').setAttribute('opacity',(0.10+near*0.55).toFixed(2));
    $('a2').setAttribute('opacity',(0.10+near*0.7).toFixed(2));
    $('a3').setAttribute('opacity',(0.12+near*0.85).toFixed(2));
  }else{
    // 无回波 = 量程内没有障碍物
    badge.textContent='前方开阔';
    badge.classList.remove('warn');
    ['a1','a2','a3'].forEach(function(id){ $(id).setAttribute('opacity','.08'); });
  }

  // 五路光电：白底读 1、压到黑线读 0，所以「0」才是有效信号，亮绿显示
  var sens=d.sens||[];
  var distinct = sens.length===5 && sens.indexOf(0)>=0;
  document.querySelectorAll('#sensors circle').forEach(function(c,i){
    var on = distinct && sens[i]===0;
    c.setAttribute('fill', on?'#2fe08a':'#24323d');
    c.setAttribute('r', on?'3.8':'3.0');
  });

  // 车灯 / 刹车灯
  var light=!!d.light;
  $('beams').setAttribute('opacity', light?'1':'0');
  $('btnlight').classList.toggle('hot', light);
  $('brake').setAttribute('opacity', (regen && v>0) ? '1' : (v>0?'0.35':'0'));

  // 开关瓦片
  document.querySelector('.tile[data-t="autopilot"]').classList.toggle('on', ap);
  document.querySelector('.tile[data-t="onepedal"]').classList.toggle('on', !!d.onepedal);
  document.querySelector('.tile[data-t="sentry"]').classList.toggle('on', !!d.sentry);
  document.querySelector('.tile[data-t="cliff"]').classList.toggle('on', !!d.cliffon);
  document.querySelector('.tile[data-t="ir"]').classList.toggle('on', !!d.ir);
  document.querySelector('.tile[data-t="line"]').classList.toggle('on', !!d.line);
  // 桌边悬空：红色常亮 + 一次性告警
  document.querySelector('.tile[data-t="cliff"]').classList.toggle('alert', !!d.cliff);
  if(d.cliff && !prevCliff) toast('桌边悬空，已自动停车', true);
  prevCliff=!!d.cliff;
  // 巡线自己结束（丢线/被避障或手动指令打断）
  if(lineBusy && !d.line){ lineBusy=false; toast('巡线结束：丢线或被接管', true); }
  if(d.line) lineBusy=true;

  // 抬头显示补充
  $('hudgear').textContent = d.gear||'P';
  $('hudmode').textContent = MODENAME[d.mode]||'标准';

  // 报警
  if(d.alert && !prevAlert) sirenOnce();
  prevAlert=d.alert;

  // 底部信息
  var parts=[];
  parts.push('信号 <b>'+d.rssi+'</b> dBm');
  parts.push('延迟 <b>'+d.rtt+'</b> ms');
  parts.push('里程 <b>'+d.odo+'</b> m');
  parts.push('本次 <b>'+d.used_mah+'</b> mAh');
  if(d.sentry) parts.push('哨兵触发 <b>'+d.hits+'</b> 次');
  parts.push('复位 <b>'+d.reset+'</b>');
  $('meta').innerHTML = parts.join('<br>');
  prevSpeed=v; prevDuty=duty;
}

function offline(){
  setOnline(false);
  linktxt.textContent='离线';
  $('meta').textContent='连不上小车，检查它是否通电且在同一 WiFi';
}

function poll(){
  fetch('/status',{cache:'no-store'}).then(function(r){return r.json();}).then(function(d){
    if(!d.online){ setOnline(false); offline(); }
    else { setOnline(true); render(d); }
  }).catch(offline).then(function(){ setTimeout(poll,380); });
}
function tickClock(){
  var n=new Date();
  $('clock').textContent=('0'+n.getHours()).slice(-2)+':'+('0'+n.getMinutes()).slice(-2);
}
tickClock(); setInterval(tickClock,20000);
poll();
</script>
</body></html>"""

ERROR_PAGE = """<!doctype html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>pyCar 未连接</title>
<style>
body{margin:0;background:#0b1015;color:#dfe8f1;font-family:-apple-system,sans-serif;
display:flex;flex-direction:column;align-items:center;justify-content:center;height:100vh;gap:12px}
h1{font-size:18px;color:#ff8a8a;margin:0}
p{font-size:13px;color:#8fa3b5;max-width:520px;text-align:center;line-height:1.6;margin:0}
a{color:#7fd1ff;font-size:14px;text-decoration:none}
</style></head><body>
<h1>连不上小车</h1>
<p>__ERR__</p>
<p>小车地址：__BOARD__<br>确认小车通电、和电脑在同一网络后刷新本页。</p>
<a href="/">重试</a>
</body></html>"""


def fetch_board(path, timeout=6):
    t0 = time.time()
    with _opener.open(BOARD + path, timeout=timeout) as resp:
        body = resp.read()
    return body, int((time.time() - t0) * 1000)


# ===== 语音：把 control/voice_daemon.py 当子进程管起来 =====
VOICE = {'proc': None, 'logfh': None}
VOICE_LOG = '/tmp/pycar_voice.log'
VOICE_QUEUE = []


def project_root():
    """项目根目录（这个脚本可能被复制到 /tmp 运行，不能只看 __file__）"""
    env = os.environ.get('CAR_PROJECT')
    if env and os.path.isdir(env):
        return env
    here = os.path.dirname(os.path.abspath(__file__))
    try:
        with open(os.path.join(here, 'project.txt'), encoding='utf-8') as f:
            p = f.read().strip()
        if p and os.path.isdir(p):
            return p
    except Exception:
        pass
    return os.path.dirname(here)


def voice_pid():
    """按 pidfile 找一个还活着的守护进程（可能是用户在终端里起的，不在 VOICE 里）。
    先用 ps 确认命令行，避免 PID 复用认错进程。"""
    try:
        with open(VOICE_PIDFILE) as f:
            pid = int(f.read().strip())
    except Exception:
        return 0
    if pid <= 0:
        return 0
    try:
        out = subprocess.run(['ps', '-p', str(pid), '-o', 'command='],
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                             timeout=2).stdout.decode('utf-8', 'replace')
    except Exception:
        return 0
    return pid if 'voice_daemon.py' in out else 0


def voice_alive():
    p = VOICE.get('proc')
    if p and p.poll() is None:
        return True
    return bool(voice_pid())


def voice_log_tail(n=800):
    try:
        with open(VOICE_LOG, 'rb') as f:
            f.seek(0, 2)
            size = f.tell()
            f.seek(max(0, size - n))
            return f.read().decode('utf-8', 'replace').strip()
    except Exception:
        return ''


def voice_error():
    """只把日志里像错误的那一行交回界面，正常退出（READY）不报错"""
    for line in reversed(voice_log_tail().splitlines()):
        s = line.strip()
        if s.startswith(('ERROR ', 'MODEL_MISSING', 'VOSK_MISSING')) or 'Error' in s:
            return s[:220]
    return ''


VOICE_RUNTIME = '/tmp/pycar_ui'
VOICE_PIDFILE = '/tmp/pycar_voice.pid'


def kill_stale_voice():
    """代理重启或手动重启时，上一轮的守护进程可能还活着并占着麦克风。
    它不在 VOICE['proc'] 里，直接再起一个会抢不到麦克风，所以先按 pidfile 清理。"""
    pid = voice_pid()
    if not pid:
        return
    if VOICE.get('proc') and VOICE['proc'].pid == pid:
        return
    try:
        os.kill(pid, 15)
        time.sleep(0.4)
    except Exception:
        pass


def terminal_launcher():
    """在 /tmp 写一个 .command：Terminal 双击/打开它就跑守护进程。
    放在 /tmp 是为了避开「终端想访问你的文稿文件夹」那次多余的 TCC 弹框。"""
    d = VOICE_RUNTIME
    script = os.path.join(d, 'voice_daemon.py')
    model = os.path.join(d, 'models', 'vosk-model-small-cn-0.22')
    if not (os.path.exists(script) and os.path.isdir(model)):
        return ''
    path = os.path.join(d, 'voice.command')
    body = ('#!/bin/bash\n'
            'export PYTHONPATH=%s/pylibs\n'
            'cd %s\n'
            '%s %s --url http://127.0.0.1:%d --model %s 2>&1 | tee -a %s\n'
            % (d, d, sys.executable, script, PORT, model, VOICE_LOG))
    try:
        with open(path, 'w') as f:
            f.write(body)
        os.chmod(path, 0o755)
        return path
    except Exception:
        return ''


def voice_start():
    if voice_alive():
        return {'ok': True, 'msg': '已在倾听'}
    kill_stale_voice()

    # 预览服务器所在的进程拿不到麦克风：macOS 只认「真正的 App」（它是个平台
    # 二进制），不会给它弹权限框，只默默喂全 0。终端是正经 App，能弹框授权，
    # 所以让 Terminal 去起守护进程；两边靠 /tmp/pycar_voice.pid 认亲。
    cmd = terminal_launcher()
    if not cmd:
        cmd = os.path.join(project_root(), 'tools', 'voice.command')
    if cmd and os.path.exists(cmd):
        try:
            subprocess.Popen(['open', '-a', 'Terminal', cmd],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return {'ok': True, 'msg': '正在终端里启动麦克风（首次请允许麦克风）'}
        except Exception:
            pass

    # 预览进程受 macOS 沙盒限制读不了 Documents，运行时副本统一放在 /tmp/pycar_ui
    script = os.path.join(VOICE_RUNTIME, 'voice_daemon.py')
    if not os.path.exists(script):
        script = os.path.join(project_root(), 'control', 'voice_daemon.py')
    if not os.path.exists(script):
        return {'ok': False, 'msg': '找不到 voice_daemon.py，请先运行 tools/serve.sh'}
    model = os.path.join(VOICE_RUNTIME, 'models', 'vosk-model-small-cn-0.22')
    if not os.path.isdir(model):
        model = os.path.join(project_root(), 'models', 'vosk-model-small-cn-0.22')
    if not os.path.isdir(model):
        return {'ok': False, 'msg': '缺少语音模型，请运行 tools/serve.sh 下载'}

    env = dict(os.environ)
    libs = os.path.join(VOICE_RUNTIME, 'pylibs')
    if os.path.isdir(libs):
        env['PYTHONPATH'] = libs + (os.pathsep + env['PYTHONPATH'] if env.get('PYTHONPATH') else '')

    cmd = [sys.executable, script, '--url', 'http://127.0.0.1:%d' % PORT, '--model', model]
    try:
        fh = open(VOICE_LOG, 'wb')
        VOICE['logfh'] = fh
        VOICE['proc'] = subprocess.Popen(cmd, stdout=fh, stderr=subprocess.STDOUT, env=env)
    except Exception as exc:
        return {'ok': False, 'msg': '启动失败：%s' % exc}
    return {'ok': True, 'msg': '正在启动麦克风'}


def voice_stop():
    p = VOICE.get('proc')
    if p and p.poll() is None:
        try:
            p.terminate()
            p.wait(timeout=2)
        except Exception:
            try:
                p.kill()
            except Exception:
                pass
    VOICE['proc'] = None
    # 用户在终端里起的守护进程不在 VOICE 里，也要能从这个开关关掉
    pid = voice_pid()
    if pid:
        try:
            os.kill(pid, 15)
            time.sleep(0.3)
        except Exception:
            pass
    if VOICE.get('logfh'):
        try:
            VOICE['logfh'].close()
        except Exception:
            pass
        VOICE['logfh'] = None
    try:
        os.remove(VOICE_PIDFILE)
    except Exception:
        pass
    del VOICE_QUEUE[:]
    return {'ok': True, 'msg': '已关闭语音'}


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.0'

    def log_message(self, fmt, *args):
        pass

    def _send(self, code, body, ctype='text/html; charset=utf-8'):
        if isinstance(body, str):
            body = body.encode()
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = self.path.split('?')[0]
        if path == '/favicon.ico':
            self.send_response(204)
            self.end_headers()
            return
        if path == '/':
            self._send(200, PAGE)
            return
        if path == '/status':
            try:
                body, ms = fetch_board('/status')
                data = json.loads(body.decode())
                data['online'] = True
                data['rtt'] = ms
            except Exception as exc:
                data = {'online': False, 'err': str(exc)}
            self._send(200, json.dumps(data), 'application/json; charset=utf-8')
            return
        # /voice/* 语音识别（本地进程，不经浏览器麦克风）
        if path == '/voice/start':
            self._send(200, json.dumps(voice_start()), 'application/json; charset=utf-8')
            return
        if path == '/voice/stop':
            self._send(200, json.dumps(voice_stop()), 'application/json; charset=utf-8')
            return
        if path == '/voice/ping':
            self._send(200, 'pong', 'text/plain; charset=utf-8')
            return
        if path == '/voice/text':
            query = self.path.split('?', 1)[1] if '?' in self.path else ''
            t = urllib.parse.parse_qs(query).get('t', [''])[0].strip()
            if t:
                VOICE_QUEUE.append(t)
                print('voice:', t)
            self._send(200, 'ok', 'text/plain; charset=utf-8')
            return
        if path == '/voice/events':
            texts = VOICE_QUEUE[:]
            del VOICE_QUEUE[:]
            data = {'alive': voice_alive(), 'texts': texts}
            if not data['alive']:
                err = voice_error()
                if err:
                    data['err'] = err
            elif 'READY' not in voice_log_tail(4000):
                # 进程活着但还没打开麦克风：多半是系统权限弹窗在等用户点允许
                data['hint'] = '麦克风权限弹窗在等你：允许后就能说话（系统设置 → 隐私与安全性 → 麦克风）'
            self._send(200, json.dumps(data), 'application/json; charset=utf-8')
            return
        # /m/ 持续运动  /c/ 定长脉冲  /g/ 档位  /t/ 开关  /v/ 车速档  /u 掉头
        prefixes = ('/c/', '/m/', '/g/', '/t/', '/v/', '/u')
        if any(path.startswith(p) for p in prefixes):
            try:
                body, ms = fetch_board(path)
                data = {'ok': True, 'msg': body.decode('utf-8', 'replace'), 'ms': ms}
            except Exception as exc:
                data = {'ok': False, 'msg': '连不上小车'}
                print('cmd %s failed: %r' % (path, exc))
            self._send(200, json.dumps(data), 'application/json; charset=utf-8')
            return
        self._send(404, ERROR_PAGE.replace('__ERR__', '404').replace('__BOARD__', BOARD))


class Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


if __name__ == '__main__':
    print('local UI on http://localhost:%d/ -> %s' % (PORT, BOARD))
    with Server(('127.0.0.1', PORT), Handler) as srv:
        srv.serve_forever()
