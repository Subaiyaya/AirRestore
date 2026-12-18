#@title 伴奏等待列 · Queue · キュー
from google.colab import files, output
from IPython.display import display, HTML
import ipywidgets as widgets
import asyncio, html, json, re, zipfile
from urllib.parse import urlsplit, parse_qs

import soundfile as sf
sys.path.insert(0, str(root))
from airrestore import audio_io, detect, links
sys.path.pop(0)

output.enable_custom_widget_manager()
display(HTML("""<div style="max-width:680px;background:#f6f1e7;border:1px solid #1e2433;
border-radius:16px;overflow:hidden;color:#1e2433;display:flex;align-items:center;padding-left:24px">
<img alt="AirRestore" width="185" src="data:image/svg+xml;base64,LOGO_DATA">
<b style="font:600 16px sans-serif;margin:auto">等待列 · Queue</b>
<img alt="" width="145" src="data:image/png;base64,CLOUD_DATA"></div>"""))
jobs = []
busy = False
halt = False
active_process = None
session_env = dict(os.environ, AIRRESTORE_HOME=str(root / "data"))
urls = widgets.Textarea(placeholder="公開網址 · URLs · 1 per line", layout=widgets.Layout(width="98%"))
fmt = widgets.Dropdown(options=[("MP3 · 320 kbps","mp3"),("WAV · 24 bit","wav24"),
                               ("WAV · float","wav32f"),("FLAC · 24 bit","flac24")], description="格式")
suffix_option = widgets.Checkbox(value=False, description="_AirRestore", indent=False,
                                 layout=widgets.Layout(width="135px"))
rows = widgets.VBox()
listening = None


def prepare_preview(source, result):
    curves = []
    original = result.parent.parent / "preview.flac"
    for path, color in [(source, "#888e9a"), (result, "#315e98")]:
        x, sr = audio_io.decode(path)
        if path == source:
            sf.write(original, x.T, sr, subtype="PCM_24")
        freq, db = detect.long_term_spectrum(x, sr)
        f, levels = detect.spectrum_for_plot(freq, db, sr, npts=480, fmin=100)
        points = " ".join(f"{hz/50:.1f},{min(135,max(0,-v)):.1f}" for hz,v in zip(f,levels) if hz <= 24000)
        dash = 'stroke-dasharray="4 3"' if path == source else ''
        curves.append(f'<polyline fill="none" stroke="{color}" {dash} points="{points}"/>')
    chart = ('<svg viewBox="0 0 480 158" style="width:100%;max-width:600px;background:#f6f1e7;'
             'border-radius:14px">' + "".join(curves) +
             '<text x="8" y="150" fill="#555">0</text><text x="190" y="150" fill="#555">10</text>'
             '<text x="390" y="150" fill="#555">20 kHz</text></svg>')
    return original, chart


def close_preview():
    global listening
    if listening is not None:
        listening["player"].value = b""
        listening = None


def compare(item):
    global listening
    collapse = listening is item
    close_preview()
    if not collapse:
        if "panel" not in item:
            selector = widgets.ToggleButtons(options=[("┄ 原音",0),("━ 修復",1)], value=1)
            player = widgets.Audio(autoplay=False, controls=True, layout=widgets.Layout(width="98%"))

            def switch(change):
                if listening is item:
                    track = item["result"] if change["new"] else item["dry"]
                    player.format = "mpeg" if track.suffix == ".mp3" else track.suffix[1:]
                    player.value = track.read_bytes()

            selector.observe(switch, names="value")
            item.update(player=player, selector=selector, switch=switch,
                        panel=widgets.VBox([selector, player, widgets.HTML(item["chart"])]))
        listening = item
        item["switch"]({"new":item["selector"].value})
    refresh()


def clear_queue(_):
    close_preview()
    jobs.clear()
    refresh()

messages = widgets.Output()


def button(label, fn):
    b = widgets.Button(description=label, layout=widgets.Layout(width="auto"))
    b.on_click(fn)
    return b


def move(item, step):
    i = jobs.index(item)
    if step is None:
        if listening is item:
            close_preview()
        jobs.remove(item)
    elif 0 <= i + step < len(jobs):
        jobs.insert(i + step, jobs.pop(i))
    refresh()


def refresh():
    controls = []
    for item in jobs:
        label = widgets.HTML("<b>" + html.escape(item["name"][:65]) + "</b> · " + item["state"])
        actions = [label]
        if item["state"] not in ("下載中","修復中","讀取歌單"):
            actions += [button(title, lambda _, i=item, d=d: move(i, d)) for title, d in
                        (("↑",-1),("↓",1),("×",None))]
        if item["state"] in ("失敗","已取消"):
            actions.append(button("重試", lambda _, i=item: retry(i)))
        if item.get("result"):
            actions.append(button("收合" if listening is item else "對比", lambda _, i=item: compare(i)))
            actions.append(button("下載", lambda _, i=item: files.download(str(i["result"]))))
        controls.append(widgets.HBox(actions, layout=widgets.Layout(flex_flow="row wrap")))
        if listening is item:
            controls.append(item["panel"])
    rows.children = controls
    begin.disabled = busy or not any(i["state"] == "等待中" for i in jobs)
    suffix_option.disabled = fmt.disabled = clear.disabled = busy
    pause.disabled = cancel.disabled = not busy


def retry(item):
    item["state"] = "等待中"
    refresh()
    if not busy:
        asyncio.create_task(run_batch(item))


def add_files(_):
    with messages:
        old = os.getcwd()
        try:
            folder = Path(tempfile.mkdtemp(dir=root))
            os.chdir(folder)
            for name, data in files.upload().items():
                path = folder / ("track-" + os.urandom(6).hex() + Path(name).suffix)
                path.write_bytes(data)
                jobs.append(dict(name="檔案 · " + name, stem=Path(name).stem, path=path, state="等待中"))
        finally:
            os.chdir(old)
    refresh()


def add_links(_):
    for url in urls.value.split():
        jobs.append(dict(name="連結 · " + url, url=url, state="等待中"))
    urls.value = ""
    refresh()


def stop_after(_):
    global halt
    halt = True
    pause.description = "這首後暫停"


def cancel_now(_):
    stop_after(None)
    if active_process and active_process.returncode is None:
        active_process.terminate()


async def call(args, text=""):
    global active_process
    active_process = await asyncio.create_subprocess_exec(
        sys.executable, *args, cwd=root, env=session_env, stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    data, err = await active_process.communicate(text.encode())
    if active_process.returncode:
        raise RuntimeError("處理失敗")
    return data.decode()


async def run_batch(only=None):
    global busy, halt, active_process
    if busy:
        return
    busy, halt = True, False
    selected = fmt.value
    refresh()
    try:
        while not halt:
            item = only or next((j for j in jobs if j["state"] == "等待中"), None)
            if not item:
                break
            try:
                folder = Path(tempfile.mkdtemp(dir=root))
                if "path" not in item:
                    url = item["url"]
                    u = urlsplit(url)
                    listing = not item.get("expanded") and ("list" in parse_qs(u.query) or
                              re.search(r"/(watch_videos|playlist|sets|album|mylist|list)(/|$)", u.path))
                    item["state"] = "讀取歌單" if listing else "下載中"
                    refresh()
                    if listing:
                        data = await call(["-c","import sys,json;from airrestore.links import playlist;"
                                          "print(json.dumps(playlist(sys.stdin.read(),details=True)))"], url)
                        listing_info = json.loads(data)
                        tracks = listing_info["items"]
                        total = listing_info["total"]
                        with messages:
                            print("讀取", len(tracks), "首", ("缺少 " + str(total-len(tracks)) + " 首") if total is not None else "可能略過不可用項目",
                                  "已下架或無法使用", listing_info["unavailable"])
                        i = jobs.index(item)
                        jobs[i:i+1] = [dict(name="連結 · " + row["name"],url=row["link"],
                                             expanded=True,state="等待中") for row in tracks]
                        only = None
                        refresh()
                        continue
                    await call(["-c","import sys,pathlib;from airrestore.links import prepare;"
                                "prepare(sys.stdin.read(),pathlib.Path(sys.argv[1]),lambda event:None)",str(folder)],url)
                    item["path"] = folder / "input.wav"
                    item["stem"] = links.media_title(folder) or item["name"].split(" · ",1)[-1]
                    item["name"] = item["stem"]
                if halt and active_process and active_process.returncode:
                    raise RuntimeError
                item["state"] = "修復中"
                refresh()
                suffix = {"mp3":".mp3","flac24":".flac"}.get(selected,".wav")
                used = [j["result"].name for j in jobs if j.get("result")]
                name = links.output_name(item["stem"], suffix, suffix_option.value, used)
                result = folder / "export" / name
                result.parent.mkdir()
                await call(["-m","airrestore",str(item["path"]),str(result),"--format",selected])
                dry, chart = await asyncio.to_thread(prepare_preview, item["path"], result)
                item.update(state="完成", name=name, result=result, dry=dry, chart=chart)
            except Exception:
                if item["state"] == "讀取歌單" and not halt:
                    with messages:
                        print("無法讀取整份歌單", item["name"])
                item["state"] = "已取消" if halt else "失敗"
            refresh()
            if only:
                break
    finally:
        busy = False
        active_process = None
        pause.description = "暫停"
        refresh()


def download_all(_):
    with zipfile.ZipFile(root/"AirRestore.zip","w") as archive:
        for item in jobs:
            if item.get("result"):
                archive.write(item["result"],item["result"].name)
    files.download(str(root/"AirRestore.zip"))


begin = button("開始 · Start",lambda _: asyncio.create_task(run_batch()))
begin.style.button_color = "#A8CBE4"
pause = button("暫停",stop_after)
cancel = button("取消",cancel_now)
clear = button("清空",clear_queue)
refresh()
display(widgets.VBox([urls,widgets.HBox([button("加入連結",add_links),button("加入檔案",add_files),fmt,suffix_option], layout=widgets.Layout(flex_flow="row wrap")),
                      rows,widgets.HBox([begin,pause,cancel,clear,button("下載 ZIP",download_all)]),messages]))
