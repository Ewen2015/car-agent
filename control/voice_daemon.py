"""离线语音识别守护进程：Mac 麦克风 → Vosk 中文模型 → 本地控制页。

由 control/local_ui.py 在打开语音开关时拉起，识别结果通过
GET /voice/text?t=... 交回控制页，由页面里的 parseVoice() 决定动作。
这样麦克风只在本地进程里用，不依赖浏览器的 Web Speech（后者在内嵌
浏览器里拿不到麦克风，而且要靠 Google 的识别服务）。

单独运行（调试用）:
    .venv/bin/python control/voice_daemon.py --url http://127.0.0.1:8765
    .venv/bin/python control/voice_daemon.py --wav /tmp/test.wav   # 用音频文件自测
"""
import argparse
import json
import os
import sys
import time
import urllib.parse
import urllib.request

# 命令词表。用语法约束识别，没在表里的话会返回 [unk]，噪声不容易误触发。
# 中文模型把「辅助驾驶」这类词拆成「辅助 驾驶」，所以两种写法都放进去。
# 只能用小模型词表里有的词：多余的词会被 Vosk 忽略（日志里会打 warning）。
# 「单踏板 / 向左 / 左前 / 右前 / 驻车挡 / 倒挡 / P挡」这些词小模型里没有，
# 说了也识别不出来，所以没放进来。
PHRASES = [
    '前进', '往前走', '向前', '向前 走', '直行', '走',
    '后退', '倒车', '往后', '向后', '退后',
    '左转', '左拐', '右转', '向右', '右拐',
    '停', '停车', '停下', '刹车', '制动', '急 停', '松开', '松手', '滑行',
    '掉头', '调头',
    '开灯', '关灯', '打开 车灯', '关闭 车灯', '车灯',
    '开 远光', '关于 远光', '关闭 远光', '关掉 远光', '远光 灯',
    '鸣笛', '喇叭',
    '辅助 驾驶', '自动 驾驶', '打开 辅助 驾驶', '关闭 辅助 驾驶', '关闭 自动 驾驶',
    '哨兵', '哨兵 模式', '打开 哨兵', '关闭 哨兵',
    '空挡', '前进 挡',
    '舒适', '舒适 模式', '标准', '标准 模式', '极速', '极速 模式',
    '抬头 显示', '打开 抬头 显示', '关闭 抬头 显示',
    '关闭 语音', '关闭 麦克风',
    '[unk]',
]

_opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def post(url, path):
    try:
        _opener.open(url + path, timeout=2).read()
        return True
    except Exception:
        return False


def emit(url, text):
    text = (text or '').strip()
    if not text or '[unk]' in text:
        return
    post(url, '/voice/text?' + urllib.parse.urlencode({'t': text}))


def make_rec(model, grammar):
    import vosk
    if grammar:
        rec = vosk.KaldiRecognizer(model, 16000, json.dumps(grammar, ensure_ascii=False))
    else:
        rec = vosk.KaldiRecognizer(model, 16000)
    rec.SetWords(True)
    return rec


def run_wav(url, path, model, grammar):
    import wave
    rec = make_rec(model, grammar)
    wf = wave.open(path, 'rb')
    while True:
        data = wf.readframes(4000)
        if not data:
            break
        if rec.AcceptWaveform(data):
            res = json.loads(rec.Result())
            emit(url, res.get('text', ''))
    emit(url, json.loads(rec.FinalResult()).get('text', ''))


def run_mic(url, model, grammar, device):
    import sounddevice as sd
    rec = make_rec(model, grammar)

    with sd.RawInputStream(samplerate=16000, blocksize=4000, device=device,
                           dtype='int16', channels=1) as stream:
        print('READY', flush=True)
        last_ping = time.time()
        last_level = time.time()
        peak = 0
        silent = 0
        while True:
            data, overflowed = stream.read(4000)
            raw = bytes(data)
            # 电平巡检：麦克风没权限时 macOS 不报错，只喂全 0，stream 看上去一切正常
            if raw:
                peak = max(peak, max(abs(v) for v in memoryview(raw).cast('h')[::37]))
            if time.time() - last_level > 2:
                quiet = (peak == 0)
                print('LEVEL', peak, flush=True)
                peak = 0
                last_level = time.time()
                # 真麦克风在安静房间也有底噪；连续 6 秒全 0 只可能是系统没给音频
                # （预览服务器被沙盒拦住时就是这样，不报错，只喂 0）
                silent = silent + 1 if quiet else 0
                if silent >= 3:
                    print('ERROR MicSilent 麦克风收到的是全 0：系统没给这个进程麦克风权限。'
                          '到 系统设置 → 隐私与安全性 → 麦克风 里勾选 Python，'
                          '或改用终端运行 ./tools/voice.sh', flush=True)
                    return
            if rec.AcceptWaveform(raw):
                res = json.loads(rec.Result())
                text = (res.get('text') or '').strip()
                if text:
                    print('HEARD', text, flush=True)
                    emit(url, text)
            # 控制页关掉或退出后，控制进程没了就跟着退，别留一个占着麦克风的孤儿
            if time.time() - last_ping > 5:
                last_ping = time.time()
                if not post(url, '/voice/ping'):
                    print('control server gone, exit', flush=True)
                    return


PIDFILE = '/tmp/pycar_voice.pid'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--url', default='http://127.0.0.1:8765')
    ap.add_argument('--model', default=os.environ.get('CAR_VOSK_MODEL', ''))
    ap.add_argument('--device', default=None, help='sounddevice 输入设备编号/名称')
    ap.add_argument('--wav', default=None, help='用音频文件代替麦克风（自测）')
    ap.add_argument('--free', action='store_true', help='不加语法约束，自由识别')
    args = ap.parse_args()

    model_dir = args.model or os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        'models', 'vosk-model-small-cn-0.22')
    if not os.path.isdir(model_dir):
        print('MODEL_MISSING', model_dir, flush=True)
        return 2

    try:
        import vosk
    except ImportError:
        print('VOSK_MISSING 请先 pip install vosk sounddevice numpy', flush=True)
        return 3

    try:
        with open(PIDFILE, 'w') as f:
            f.write(str(os.getpid()))
    except Exception:
        pass

    vosk.SetLogLevel(-1)
    model = vosk.Model(model_dir)
    grammar = None if args.free else PHRASES

    try:
        if args.wav:
            run_wav(args.url, args.wav, model, grammar)
        else:
            run_mic(args.url, model, grammar, args.device)
    except KeyboardInterrupt:
        pass
    except Exception as exc:
        print('ERROR %s: %s' % (type(exc).__name__, exc), flush=True)
        return 4
    return 0


if __name__ == '__main__':
    sys.exit(main())
