"""RAG:文件切塊 + TF-IDF 向量庫(stdlib,可持久化為 JSON)。"""
import json
import math
import os
import re
from collections import Counter

from .docreader import DOC_EXT, TEXT_EXT, DocError, read_document
from .lexer import STError

# E9 U3b:隨套件安裝的範例廠內 SOP(虛構;由 tools/build_samples.py 從 examples/docs/sop/ 等產生)
SAMPLE_SOP = os.path.join(os.path.dirname(os.path.abspath(__file__)), "samples", "sop_docs.json")


def sample_sop():
    """範例廠內 SOP:{name, description, docs: [{name, file, text}], queries, demo};Web「載入範例廠內 SOP」與
    `plc-st index --sample` 共用。"""
    with open(SAMPLE_SOP, encoding="utf-8") as f:
        return json.load(f)


def tokenize(text):
    """英數詞 + CJK 單字/雙字(bigram),不分大小寫。"""
    text = text.lower()
    toks = re.findall(r"[a-z0-9_]+", text)
    for run in re.findall(r"[一-鿿]+", text):
        toks.extend(run)
        toks.extend(run[i:i + 2] for i in range(len(run) - 1))
    return toks


def chunk_text(text, size=800, overlap=100):
    """依段落累積切塊;超長段落以固定視窗硬切(含重疊)。"""
    if size <= 0 or not 0 <= overlap < size:
        raise ValueError(f"invalid chunking: need size > 0 and 0 <= overlap < size (got {size}, {overlap})")
    chunks, cur = [], ""
    for para in re.split(r"\n\s*\n", text):
        para = para.strip()
        if not para:
            continue
        while len(para) > size:
            if cur:
                chunks.append(cur)
                cur = ""
            chunks.append(para[:size])
            para = para[size - overlap:]
        if cur and len(cur) + len(para) + 2 > size:
            chunks.append(cur)
            cur = ""
        cur = f"{cur}\n\n{para}" if cur else para
    if cur:
        chunks.append(cur)
    return chunks


class VectorStore:
    def __init__(self, embedder=None):
        self.docs = []  # {"source", "text"}
        self.embedder = embedder  # None → TF-IDF;否則 dense 向量(cosine)
        self._vecs = []
        self._tf = []
        self._idf = {}

    def add_text(self, source, text, size=800, overlap=100, reindex=True):
        for c in chunk_text(text, size, overlap):
            self.docs.append({"source": source, "text": c})
        if reindex:
            self._index()

    def add_file(self, path, **kw):
        if not os.path.exists(path):
            raise DocError(f"找不到檔案:{path}")
        self.add_text(path, read_document(path), **kw)

    def add_path(self, path, exclude=(), **kw):
        """加入檔案或資料夾(遞迴);exclude 內的路徑(如輸出索引檔)會略過。全部讀完才重建一次索引。
        資料夾裡讀不了的檔案(損壞、掃描 PDF……)略過,傳回 [(路徑, 原因)];Word 開啟中的暫存檔(~$ 開頭)不算。"""
        skip = {os.path.realpath(e) for e in exclude}
        if os.path.isdir(path):
            files = [os.path.join(root, n)
                     for root, _, names in sorted(os.walk(path))
                     for n in sorted(names)
                     if os.path.splitext(n)[1].lower() in TEXT_EXT | DOC_EXT and not n.startswith(("~$", "._"))]
        else:
            files = [path]
        skipped = []
        for f in files:
            if os.path.realpath(f) not in skip:
                try:
                    self.add_file(f, reindex=False, **kw)
                except STError as e:
                    if not os.path.isdir(path):
                        raise STError(f"{os.path.basename(path)}:{e}") from None
                    skipped.append((f, str(e)))
        self._index()
        return skipped

    def reindex(self):
        """以 add_text(..., reindex=False) 批次加入多份文件後,重建一次索引。"""
        self._index()

    def _index(self):
        if self.embedder:
            self._vecs = self._embed_all([d["text"] for d in self.docs])
        self._tf = [Counter(tokenize(d["text"])) for d in self.docs]
        df = Counter(t for tf in self._tf for t in tf)
        n = len(self.docs)
        self._idf = {t: math.log((1 + n) / (1 + c)) + 1 for t, c in df.items()}

    def _embed_all(self, texts, batch=64):
        out = []
        for i in range(0, len(texts), batch):
            out.extend(self.embedder.embed(texts[i:i + batch]))
        return out

    def _vec(self, tf):
        v = {t: (1 + math.log(c)) * self._idf[t] for t, c in tf.items() if t in self._idf}
        norm = math.sqrt(sum(x * x for x in v.values()))
        return v, norm

    def search(self, query, k=4, min_score=0.05):
        if self.embedder:
            from .embed import cosine
            q = self.embedder.embed([query])[0]
            out = [(cosine(q, v), d) for d, v in zip(self.docs, self._vecs)]
            out = [x for x in out if x[0] >= min_score]
            out.sort(key=lambda x: -x[0])
            return [(s, d["source"], d["text"]) for s, d in out[:k]]
        q, qn = self._vec(Counter(tokenize(query)))
        if not qn:
            return []
        out = []
        for d, tf in zip(self.docs, self._tf):
            v, vn = self._vec(tf)
            if not vn:
                continue
            s = sum(w * v.get(t, 0) for t, w in q.items()) / (qn * vn)
            if s >= min_score:
                out.append((s, d))
        out.sort(key=lambda x: -x[0])
        return [(s, d["source"], d["text"]) for s, d in out[:k]]

    def context(self, query, k=4):
        """回傳可直接傳給 build_prompt(context=) 的片段列表。"""
        return [f"[{src}]\n{text}" for _, src, text in self.search(query, k)]

    def save(self, path):
        with open(path, "w", encoding="utf-8") as f:
            data = {"docs": self.docs}
            if self.embedder:
                data["embedder"] = self.embedder.spec()
                data["vectors"] = self._vecs
            json.dump(data, f, ensure_ascii=False)

    @classmethod
    def load(cls, path, **embed_kw):
        """載入索引;若索引含 embedder 規格則重建同一 embedder(查詢向量需同模型)。"""
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            docs = data["docs"]
            if not all(isinstance(d["source"], str) and isinstance(d["text"], str) for d in docs):
                raise TypeError
        except FileNotFoundError:
            raise STError(f"找不到索引檔:{path}(先用 plc-st index 建立)") from None
        except (ValueError, KeyError, TypeError):
            raise STError(f"{path} 不是 plc-st index 產生的索引檔") from None
        s = cls()
        s.docs = docs
        spec = data.get("embedder")
        if spec:
            from .embed import make_embedder
            kw = {"model": spec["model"], "base_url": spec.get("base_url"), **embed_kw}
            s.embedder = make_embedder(spec["name"], **kw)
            s._vecs = data["vectors"]
        else:
            s._index()
        return s
