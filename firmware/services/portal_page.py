# The page the phone sees: one self-contained document, nothing is loaded from outside.
# $name$ is a value given to fill() or else a text key of ui/lang. Look: the gadget's own
# display (light on black, thin lines, one big number), no colour except for errors.
from core import zones
from services.portal_form import LANGS
from ui import i18n
from ui.i18n import tr

HEAD = """<!DOCTYPE html>
<html lang="$code$"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>$p_title$</title><style>
:root{color-scheme:dark}
*{box-sizing:border-box}
body{margin:0;background:#0a0a09;color:#f3f2ed;font:17px/1.4 system-ui,-apple-system,Roboto,sans-serif}
main{max-width:26rem;margin:auto;padding:22px 20px 36px}
svg{display:block;width:76px;height:30px}
.clock{font-size:68px;line-height:1;font-weight:300;letter-spacing:-.03em;font-variant-numeric:tabular-nums;margin:26px 0 6px}
small,.date{color:#a5a39b;font-size:15px}
small{display:block;margin-top:7px}
section{border-top:1px solid #2b2a27;padding:20px 0}
h1{font-size:30px;font-weight:500;margin:28px 0 8px}
label,legend{display:block;font-weight:500;margin-bottom:8px;padding:0}
label.on{display:flex;justify-content:space-between;align-items:center;gap:16px;margin:18px 0 22px;min-height:28px}
input,select,button{font:inherit;color:inherit}
input[type=text],input[type=password],select{display:block;width:100%;height:50px;padding:0 14px;background:#161614;border:1px solid #45433e;border-radius:9px}
input::placeholder{color:#87857d}
input[type=checkbox]{width:26px;height:26px;margin:0;flex:none;accent-color:#f3f2ed}
:focus-visible{outline:2px solid #f3f2ed;outline-offset:2px}
fieldset{border:0;margin:0;padding:0}
.two{display:grid;grid-template-columns:1fr 1fr;gap:10px}
.two label{position:relative;margin:0}
.two input{position:absolute;opacity:0;inset:0;width:100%;height:100%;margin:0}
.two span{display:block;text-align:center;line-height:48px;border:1px solid #45433e;border-radius:9px}
.two input:checked+span{background:#f3f2ed;border-color:#f3f2ed;color:#0a0a09}
.two input:focus-visible+span{outline:2px solid #f3f2ed;outline-offset:2px}
.pw{position:relative;margin-top:10px}
.pw input{padding-right:104px}
.pw button{position:absolute;right:0;top:0;height:50px;padding:0 14px;background:none;border:0;color:#c9c7be;font-size:15px}
.go{width:100%;height:54px;background:#f3f2ed;color:#0a0a09;border:0;border-radius:9px;font-weight:600}
.bad{color:#ffa287;margin:8px 0 0;font-size:15px}
dl{margin:24px 0 0}dl div{display:flex;justify-content:space-between;gap:20px;border-top:1px solid #2b2a27;padding:14px 0}
dt{color:#a5a39b}dd{margin:0;text-align:right;overflow-wrap:anywhere}
</style></head><body><main>
<svg viewBox="0 0 76 30" fill="#f3f2ed" aria-hidden="true"><path d="M0 30 24 0 38 18 48 8 76 30z"/><circle cx="66" cy="5" r="3"/></svg>
"""

FORM = """<form method="post" action="/save">
<input type="hidden" name="k" value="$token$"><input type="hidden" name="t" id="t">
<div class="clock" id="c">--:--</div><div class="date"><span id="d"></span>$p_phone_time$</div>
<label class="on"><span>$p_clock$</span><input type="checkbox" id="ct" checked></label>$e_t$
<section><label for="tz">$p_city$</label>
<select name="tz" id="tz" data-keep="$keep$">$cities$</select><small id="zn" data-y="$p_city_tz$" data-n="$p_city_no$" hidden></small>$e_tz$</section>
<section><label for="geo">$p_geo$</label>
<input type="text" name="geo" id="geo" value="$geo$" placeholder="55.79, 49.12" maxlength="60" autocomplete="off">
$e_geo$<small>$p_geo_hint$</small></section>
<section><label for="ssid">$p_wifi$</label>
<input type="text" name="ssid" id="ssid" value="$ssid$" placeholder="$net$" maxlength="32" autocomplete="off" autocapitalize="none" autocorrect="off" spellcheck="false">$e_ssid$
<div class="pw"><input type="password" name="pw" id="pw" placeholder="$p_pw$" aria-label="$p_pw$" maxlength="63" autocomplete="off"><button type="button" id="sh" data-h="$p_hide$" aria-pressed="false">$p_show$</button></div>$e_pw$
<small>$p_wifi_hint$</small></section>
<section><fieldset><legend>$p_lang$</legend><div class="two">$langs$</div></fieldset></section>
<button class="go">$p_save$</button></form>
<script>
(function(){
function q(i){return document.getElementById(i)}
function p(n){return(n<10?"0":"")+n}
function tick(){var n=new Date();q("c").textContent=p(n.getHours())+":"+p(n.getMinutes())+":"+p(n.getSeconds());
q("d").textContent=n.toLocaleDateString("$code$",{weekday:"long",day:"numeric",month:"long"})+" \\u00b7 "}
tick();setInterval(tick,250);
var y=new Date().getFullYear(),a=-new Date(y,0,1).getTimezoneOffset(),b=-new Date(y,6,1).getTimezoneOffset(),
std=Math.min(a,b),dst=a!=b?1:0,s=q("tz"),o=s.options,f=-1,i;
function fit(e,x){return e.getAttribute("data-o")==std&&(!x||e.getAttribute("data-d")==dst)}
if(!s.getAttribute("data-keep")&&!fit(o[s.selectedIndex],1)){
for(i=0;i<o.length&&f<0;i++)if(fit(o[i],1))f=i;
for(i=0;i<o.length&&f<0;i++)if(fit(o[i],0))f=i;
if(f>=0)s.selectedIndex=f;
q("zn").textContent=q("zn").getAttribute(f>=0?"data-y":"data-n");q("zn").hidden=false;
s.onchange=function(){q("zn").hidden=true}}
var hid=q("sh").textContent;q("sh").onclick=function(){var w=q("pw"),h=w.type=="password";w.type=h?"text":"password";
this.textContent=h?this.getAttribute("data-h"):hid;this.setAttribute("aria-pressed",h)};
var bad=document.querySelector(".bad");if(bad)bad.scrollIntoView({block:"center"});
document.forms[0].onsubmit=function(){q("t").value=q("ct").checked?Date.now():""}
})();
</script>"""

DONE = """<h1>$p_done$</h1><div class="date">$p_done_hint$</div><dl>$rows$</dl>"""
ERROR = """<h1>$p_failed$</h1><div class="date">$why$</div><p><a href="/" style="color:inherit">$p_again$</a></p>"""
END = "</main></body></html>"


def esc(s):
    """Text for HTML, attributes included."""
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;") \
        .replace('"', "&quot;").replace("'", "&#39;")


def fill(tpl, values):
    """Values go in as they are: escape them with esc(). Our own texts are escaped here."""
    parts = (HEAD + tpl + END).split("$")
    for i in range(1, len(parts), 2):
        v = values.get(parts[i])
        parts[i] = esc(tr(parts[i])) if v is None else v
    return "".join(parts).encode()


def form_page(token, tz, geo, lang, net, ssid="", bad=None):
    """The form; bad = {field: error text key} when it comes back with mistakes."""
    bad = bad or {}
    if lang not in LANGS:
        lang = LANGS[0]
    cities = "".join(['<option value="%s" data-o="%d" data-d="%d"%s>%s, %s</option>' % (
        z[0], z[3], 1 if z[4] else 0, " selected" if z[0] == tz else "",
        esc(i18n.city(z)), esc(i18n.zone_label(z))) for z in zones.ZONES])
    langs = "".join(['<label><input type="radio" name="lang" value="%s"%s><span>%s</span></label>' % (
        c, " checked" if c == lang else "", i18n.lang_name(c)) for c in LANGS])
    values = {"code": i18n.code(), "token": token, "keep": "1" if bad else "", "cities": cities,
              "langs": langs, "geo": esc(geo), "ssid": esc(ssid),
              "net": esc(tr("p_net_saved") % net if net else tr("p_ssid"))}
    for f in ("t", "tz", "geo", "ssid", "pw"):
        values["e_" + f] = '<p class="bad" role="alert">%s</p>' % esc(tr(bad[f])) if f in bad else ""
    return fill(FORM, values)


def done_page(rows):
    return fill(DONE, {"code": i18n.code(), "rows": "".join(
        ["<div><dt>%s</dt><dd>%s</dd></div>" % (esc(k), esc(v)) for k, v in rows])})


def error_page(key):
    return fill(ERROR, {"code": i18n.code(), "why": esc(tr(key))})
