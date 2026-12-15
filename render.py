"""GitHub-style Markdown -> safe HTML: sanitized, copy buttons on code, mixed Arabic/English text."""
import re, html
from functools import lru_cache
from html.parser import HTMLParser
from markdown_it import MarkdownIt

VID_EXT = {"mp4", "webm", "m4v"}
YT = re.compile(r"(?:youtube\.com/(?:watch\?(?:.*&)?v=|embed/|shorts/)|youtu\.be/)([\w-]{11})")
GH_VIDEO = re.compile(r"^https://github\.com/user-attachments/assets/[\w-]+$")
URL_RE = re.compile(r"https?://[A-Za-z0-9\-._~:/?#\[\]@!$&()*+,;=%]+")

_md = MarkdownIt("commonmark", {"html": True}).enable(["table", "strikethrough"])

ALLOWED = {"p", "br", "hr", "h1", "h2", "h3", "h4", "h5", "h6", "strong", "b", "em", "i", "del", "s", "strike",
           "code", "pre", "kbd", "sub", "sup", "mark", "ins", "abbr", "blockquote", "ul", "ol", "li", "a", "img",
           "table", "thead", "tbody", "tfoot", "tr", "th", "td", "caption", "details", "summary", "div", "span",
           "center", "picture", "video", "source", "dl", "dt", "dd"}
VOID = {"br", "hr", "img", "source"}
DROP = {"script", "style", "iframe", "object", "noscript", "template", "svg", "math", "textarea", "title", "head"}
ATTRS = {"a": ("href", "title"), "img": (), "abbr": ("title",), "ol": ("start",), "details": ("open",),
         "video": ("src", "poster"), "source": ("src", "type"),
         "td": ("colspan", "rowspan"), "th": ("colspan", "rowspan")}
ALIGN = {"p", "div", "h1", "h2", "h3", "h4", "h5", "h6", "td", "th"}
esc = lambda s: html.escape(s, quote=True)
esct = lambda s: html.escape(s, quote=False)


def safe_url(u, kind="a"):
    u = re.sub(r"[\x00-\x20\x7f]+", "", u or "")      # strip control chars used to hide schemes
    low = u.lower()
    if low.startswith(("http://", "https://", "/uploads/")):
        return u
    if kind == "a" and (u.startswith("#") or low.startswith("mailto:")):
        return u
    return ""


def is_video(url):
    return bool(GH_VIDEO.match(url)) or url.lower().split("?")[0].rsplit(".", 1)[-1] in VID_EXT


def media_html(url, tag="div"):
    """Image, video file or YouTube link -> the right HTML."""
    if not url:
        return ""
    m = YT.search(url)
    if m:
        inner = ('<iframe src="https://www.youtube-nocookie.com/embed/%s" loading="lazy" allowfullscreen '
                 'referrerpolicy="strict-origin-when-cross-origin"></iframe>' % m.group(1))
    elif is_video(url):
        inner = '<video src="%s" controls preload="metadata" playsinline></video>' % esc(url)
    else:
        inner = '<img src="%s" alt="" loading="lazy">' % esc(url)
    return '<%s class="media">%s</%s>' % (tag, inner, tag)


class Clean(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out, self.stack, self.skip, self.lang_idx = [], [], [], 0

    def result(self):
        while self.stack:
            self._pop()
        return "".join(self.out)

    def _pop(self):
        t = self.stack.pop()
        self.out.append("</pre></div>" if t == "pre" else "</%s>" % t)
        return t

    def handle_starttag(self, tag, attrs):
        self._open(tag, attrs)

    def handle_startendtag(self, tag, attrs):
        self._open(tag, attrs, True)

    def handle_endtag(self, tag):
        if self.skip:
            if tag == self.skip[-1]:
                self.skip.pop()
            return
        if tag in ALLOWED and tag not in VOID and tag in self.stack:
            while self._pop() != tag:
                pass

    def _open(self, tag, attrs, selfclose=False):
        if self.skip:
            if tag == self.skip[-1] and not selfclose:
                self.skip.append(tag)
            return
        if tag in DROP:
            if not selfclose:
                self.skip.append(tag)
            return
        if tag not in ALLOWED or (tag == "source" and "video" not in self.stack):
            return
        a = {k.lower(): (v or "") for k, v in attrs}
        if tag == "img":
            return self._img(a)
        if tag == "pre":
            self.out.append('<div class="code" dir="ltr"><div class="codebar"><span>')
            self.lang_idx = len(self.out)
            self.out.append("text")
            self.out.append('</span><button type="button" class="copy">Copy</button></div><pre>')
            self.stack.append("pre")
            return
        parts = []
        for k in ATTRS.get(tag, ()):
            if k not in a:
                continue
            v = a[k].strip()
            if k == "open":
                parts.append("open")
                continue
            if k == "href":
                v = safe_url(v, "a")
            elif k in ("src", "poster"):
                v = safe_url(v, "img")
            elif k in ("colspan", "rowspan", "start"):
                v = v if re.fullmatch(r"\d{1,4}", v) else ""
            elif k == "type":
                v = v if re.fullmatch(r"video/[\w.+-]{1,20}", v) else ""
            else:
                v = v[:200]
            if v:
                parts.append('%s="%s"' % (k, esc(v)))
        if tag == "a":
            href = next((p for p in parts if p.startswith("href=")), "")
            if not href:
                return
            if href.startswith('href="http'):
                parts += ['rel="noopener nofollow"', 'target="_blank"']
        if tag in ALIGN:
            al = a.get("align", "").strip().lower()
            if not al and tag in ("td", "th"):
                m = re.fullmatch(r"\s*text-align:\s*(left|right|center)\s*;?\s*", a.get("style", ""))
                al = m.group(1) if m else ""
            if al in ("left", "center", "right"):
                parts.append('align="%s"' % al)
        if tag == "code":
            m = re.fullmatch(r"language-([\w+#.-]{1,30})", a.get("class", "").strip())
            if m:
                parts.append('class="%s"' % esc(m.group(0)))
                if self.stack and self.stack[-1] == "pre":
                    self.out[self.lang_idx] = esct(m.group(1))
        extra = ' controls preload="metadata" playsinline' if tag == "video" else ""
        self.out.append("<%s%s%s>" % (tag, "".join(" " + p for p in parts), extra))
        if tag in VOID:
            return
        if selfclose:
            self.out.append("</%s>" % tag)
        else:
            self.stack.append(tag)

    def _img(self, a):
        src = safe_url(a.get("src", ""), "img")
        if not src:
            return
        if YT.search(src) or is_video(src):
            self.out.append(media_html(src, "span"))
            return
        s = 'src="%s" alt="%s" loading="lazy"' % (esc(src), esc(a.get("alt", "")[:300]))
        if a.get("title"):
            s += ' title="%s"' % esc(a["title"][:200])
        for k in ("width", "height"):
            if re.fullmatch(r"\d{1,4}", a.get(k, "").strip()):
                s += ' %s="%s"' % (k, a[k].strip())
        self.out.append("<img %s>" % s)

    def handle_data(self, data):
        if self.skip:
            return
        if {"a", "pre", "code"} & set(self.stack):
            self.out.append(esct(data))
            return
        pos = 0                                           # GitHub-style autolink of bare URLs
        for m in URL_RE.finditer(data):
            url, trail = m.group(0), ""
            while url and (url[-1] in ".,;:!?" or (url[-1] == ")" and url.count("(") < url.count(")"))):
                trail, url = url[-1] + trail, url[:-1]
            self.out.append(esct(data[pos:m.start()]))
            if len(url) > 8:
                self.out.append('<a href="%s" rel="noopener nofollow" target="_blank">%s</a>' % (esc(url), esct(url)))
            else:
                self.out.append(esct(url))
            self.out.append(esct(trail))
            pos = m.end()
        self.out.append(esct(data[pos:]))


EMBED = re.compile(r'<p><a href="([^"]+)" rel="noopener nofollow" target="_blank">([^<]*)</a></p>')
HEAD = re.compile(r"<h([1-6])>(.*?)</h\1>", re.S)
TASK = re.compile(r"<li>(\s*<p>)?\[([ xX])\] ")
DIRS = re.compile(r"<(p|h[1-6]|blockquote|ul|ol|td|th|summary)(\s[^>]*)?>")


def _embed(m):
    url, text = html.unescape(m.group(1)), html.unescape(m.group(2)).strip()
    if text == url and (YT.search(url) or is_video(url)):
        return media_html(url)
    return m.group(0)


@lru_cache(maxsize=64)
def render(text, prefix="", d="auto"):
    c = Clean()
    c.feed(_md.render(text or ""))
    c.close()
    h = c.result()
    h = EMBED.sub(_embed, h)
    seen = {}

    def head(m):
        n, inner = m.group(1), m.group(2)
        slug = re.sub(r"[^\w\- ]", "", html.unescape(re.sub(r"<[^>]+>", "", inner)).strip().lower()).replace(" ", "-") or "section"
        k = seen.get(slug, 0)
        seen[slug] = k + 1
        sid = prefix + slug + ("-%d" % k if k else "")
        return '<h%s id="%s"><a class="anchor" href="#%s" aria-hidden="true">#</a>%s</h%s>' % (n, sid, sid, inner, n)

    h = HEAD.sub(head, h)
    h = TASK.sub(lambda m: '<li class="task">%s<input type="checkbox" disabled%s> ' %
                 (m.group(1) or "", " checked" if m.group(2) in "xX" else ""), h)
    h = h.replace("<table>", '<div class="tbl"><table>').replace("</table>", "</table></div>")
    d = d if d in ("auto", "ltr", "rtl") else "auto"
    return DIRS.sub(lambda m: '<%s%s dir="%s">' % (m.group(1), m.group(2) or "", d), h)   # per-block text direction
