// Generated from Ignaris Card Studio (src/render, src/model, src/platform) by build-renderer.mjs. Do not edit.
(() => {
  // ../../affinity-card-automator/src/model/defaults.ts
  function defaultExportSettings() {
    return {
      filePattern: "{Set}_{Number}_{Name}",
      scale: 1,
      includeBleed: true,
      pdfPage: "A4",
      pdfGapMm: 0,
      pdfCropMarks: true,
      pdfBleed: false,
      pdfUseQty: true,
      pdfJpegQuality: 0.92
    };
  }
  function normalizeProject(p) {
    const d = defaultExportSettings();
    return {
      format: "ignaris-card-studio",
      version: 1,
      name: p.name ?? "Untitled",
      fields: p.fields ?? [],
      cards: p.cards ?? [],
      templates: p.templates ?? [],
      rules: p.rules ?? [],
      defaultTemplateId: p.defaultTemplateId,
      lookups: p.lookups ?? [],
      assets: p.assets ?? [],
      artFolders: p.artFolders ?? ["art"],
      artFolderSets: p.artFolderSets,
      playtestLive: p.playtestLive,
      dataSource: p.dataSource,
      exportSettings: { ...d, ...p.exportSettings ?? {} }
    };
  }

  // ../../affinity-card-automator/src/platform.ts
  var sepOf = (p) => p.includes("\\") && !p.includes("/") ? "\\" : p.includes("\\") ? "\\" : "/";
  var path = {
    sep: sepOf,
    normalize(p) {
      return p.replace(/[\\/]+/g, sepOf(p));
    },
    join(...parts) {
      const nonEmpty = parts.filter(Boolean);
      if (!nonEmpty.length) return "";
      const sep = sepOf(nonEmpty[0]);
      const joined = nonEmpty.join(sep).replace(/[\\/]+/g, sep);
      const isUnc = joined.startsWith(sep + sep);
      const out = [];
      for (const seg of joined.split(sep)) {
        if (seg === ".") continue;
        if (seg === ".." && out.length && out[out.length - 1] !== ".." && out[out.length - 1] !== "") out.pop();
        else out.push(seg);
      }
      return (isUnc ? sep : "") + out.join(sep);
    },
    dirname(p) {
      const i = Math.max(p.lastIndexOf("/"), p.lastIndexOf("\\"));
      return i <= 0 ? i === 0 ? p[0] : "." : p.slice(0, i);
    },
    basename(p, ext) {
      const b = p.slice(Math.max(p.lastIndexOf("/"), p.lastIndexOf("\\")) + 1);
      return ext && b.toLowerCase().endsWith(ext.toLowerCase()) ? b.slice(0, -ext.length) : b;
    },
    extname(p) {
      const b = path.basename(p);
      const i = b.lastIndexOf(".");
      return i > 0 ? b.slice(i) : "";
    },
    stem(p) {
      const b = path.basename(p);
      const i = b.lastIndexOf(".");
      return i > 0 ? b.slice(0, i) : b;
    },
    isAbsolute(p) {
      return /^([a-zA-Z]:[\\/]|[\\/])/.test(p);
    },
    relative(from, to) {
      const norm2 = (s) => s.replace(/[\\/]+/g, "/").replace(/\/$/, "");
      const a = norm2(from).split("/");
      const b = norm2(to).split("/");
      const ci = /^[a-zA-Z]:$/.test(a[0] ?? "");
      const eq = (x, y) => ci ? x.toLowerCase() === y.toLowerCase() : x === y;
      if (!eq(a[0] ?? "", b[0] ?? "")) return to;
      let i = 0;
      while (i < a.length && i < b.length && eq(a[i], b[i])) i++;
      const rel = [...a.slice(i).map(() => ".."), ...b.slice(i)].join("/");
      return rel || ".";
    },
    resolve(baseDir, p) {
      return path.isAbsolute(p) ? path.normalize(p) : path.join(baseDir, p);
    }
  };
  var MockFs = class {
    files = /* @__PURE__ */ new Map();
    mtimes = /* @__PURE__ */ new Map();
    watchers = /* @__PURE__ */ new Map();
    openQueue = [];
    folderQueue = [];
    saveQueue = [];
    key(p) {
      return p.replace(/[\\/]+/g, "/");
    }
    write(p, data) {
      const k = this.key(p);
      this.files.set(k, data);
      this.mtimes.set(k, Date.now());
      this.watchers.get(k)?.forEach((cb) => cb());
    }
    writeText(p, t) {
      this.write(p, new TextEncoder().encode(t));
    }
  };
  function pickViaInput(multi, accept, fs) {
    return new Promise((resolve) => {
      const input = document.createElement("input");
      input.type = "file";
      input.multiple = multi;
      input.accept = accept;
      input.onchange = async () => {
        const out = [];
        for (const f of Array.from(input.files ?? [])) {
          const p = `/uploads/${f.name}`;
          fs.write(p, new Uint8Array(await f.arrayBuffer()));
          out.push(p);
        }
        resolve(out);
      };
      input.click();
    });
  }
  function browserApi() {
    const fs = window.__mockFs ??= new MockFs();
    const notFound = (p) => new Error(`ENOENT: ${p}`);
    return {
      isDesktop: false,
      async openFiles(o) {
        if (fs.openQueue.length) return fs.openQueue.shift();
        const accept = (o.filters ?? []).flatMap((f) => f.extensions.map((e) => e === "*" ? "" : "." + e)).join(",");
        return pickViaInput(!!o.multi, accept, fs);
      },
      async openFolder() {
        return fs.folderQueue.shift() ?? "/projects";
      },
      async saveFile(o) {
        return fs.saveQueue.shift() ?? o.defaultPath ?? "/exports/output";
      },
      async readFile(p) {
        const d = fs.files.get(fs.key(p));
        if (!d) throw notFound(p);
        return d;
      },
      async readText(p) {
        return new TextDecoder().decode(await this.readFile(p));
      },
      async writeFile(p, data) {
        fs.write(p, data);
        if (window.__downloadExports && fs.key(p).startsWith("/exports")) {
          const a = document.createElement("a");
          a.href = URL.createObjectURL(new Blob([data]));
          a.download = path.basename(p);
          a.click();
        }
      },
      async writeText(p, t) {
        fs.writeText(p, t);
      },
      async exists(p) {
        const k = fs.key(p).replace(/\/$/, "");
        if (fs.files.has(k)) return true;
        for (const f of fs.files.keys()) if (f.startsWith(k + "/")) return true;
        return false;
      },
      async mkdir() {
      },
      async listDir(p, recursive) {
        const k = fs.key(p).replace(/\/$/, "") + "/";
        const out = [];
        const seenDirs = /* @__PURE__ */ new Set();
        for (const f of fs.files.keys()) {
          if (!f.startsWith(k)) continue;
          const rest = f.slice(k.length);
          if (!recursive && rest.includes("/")) {
            const d = rest.split("/")[0];
            if (!seenDirs.has(d)) {
              seenDirs.add(d);
              out.push({ name: d, path: k + d, isDir: true });
            }
            continue;
          }
          out.push({ name: rest.split("/").pop(), path: f, isDir: false });
        }
        return out;
      },
      async copyFile(from, to) {
        fs.write(to, await this.readFile(from));
      },
      async rename(from, to) {
        fs.write(to, await this.readFile(from));
        fs.files.delete(fs.key(from));
      },
      async stat(p) {
        const k = fs.key(p);
        const d = fs.files.get(k);
        return d ? { mtime: fs.mtimes.get(k) ?? 0, size: d.byteLength } : null;
      },
      watchFile(p, cb) {
        const k = fs.key(p);
        if (!fs.watchers.has(k)) fs.watchers.set(k, /* @__PURE__ */ new Set());
        fs.watchers.get(k).add(cb);
        return () => fs.watchers.get(k)?.delete(cb);
      },
      showInFolder() {
      },
      openPath() {
      },
      async getRecent() {
        try {
          return JSON.parse(localStorage.getItem("ics.recent") ?? "[]");
        } catch {
          return [];
        }
      },
      async addRecent(p, name) {
        const list = (await this.getRecent()).filter((r) => r.path !== p);
        list.unshift({ path: p, name, opened: Date.now() });
        localStorage.setItem("ics.recent", JSON.stringify(list.slice(0, 12)));
      },
      async fetchSheet(url) {
        const res = await fetch(url, { cache: "no-store" });
        if (!res.ok || (res.headers.get("content-type") ?? "").includes("text/html")) throw new Error('Google would not hand over the sheet. Share it as "Anyone with the link" (Viewer)');
        return { bytes: new Uint8Array(await res.arrayBuffer()), name: "Google Sheet" };
      },
      async sheetScript(url, body) {
        const res = await fetch(url, body === void 0 ? { cache: "no-store" } : { method: "POST", body: JSON.stringify(body) });
        return res.text();
      },
      async trashInProject(_root, files) {
        for (const f of files) fs.files.delete(fs.key(f));
        return files.length;
      },
      async clearCache() {
        return 0;
      },
      async trashProject(p) {
        const dir = p.slice(0, p.lastIndexOf("/") + 1);
        for (const k of [...fs.files.keys()]) if (k.startsWith(fs.key(dir))) fs.files.delete(k);
        localStorage.setItem("ics.recent", JSON.stringify((await this.getRecent()).filter((r) => r.path !== p)));
        return "folder";
      },
      async documentsDir() {
        return "/projects";
      },
      setTitle(t) {
        document.title = t;
      },
      onMenu() {
        return () => {
        };
      },
      setDirty() {
      }
    };
  }
  var api = { ...window.studio ?? browserApi() };

  // ../../affinity-card-automator/src/render/images.ts
  var IMAGE_EXTS = [".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".svg", ".avif"];
  var isImageFile = (p) => IMAGE_EXTS.includes(path.extname(p).toLowerCase());
  var key = (s) => s.trim().toLowerCase().replace(/\\/g, "/");
  var ImageIndex = class {
    constructor(projectDir) {
      this.projectDir = projectDir;
    }
    projectDir;
    rev = 0;
    byKey = /* @__PURE__ */ new Map();
    assetByKey = /* @__PURE__ */ new Map();
    files = [];
    /** Per set: its own folders' files, then the files of folders with no set. */
    bySet = /* @__PURE__ */ new Map();
    general = /* @__PURE__ */ new Map();
    async build(project2) {
      const byKey = /* @__PURE__ */ new Map();
      const assetByKey = /* @__PURE__ */ new Map();
      const files = [];
      const general = /* @__PURE__ */ new Map();
      const bySet = /* @__PURE__ */ new Map();
      const sets = project2.artFolderSets ?? {};
      for (const a of project2.assets) {
        if (a.kind !== "image") continue;
        const abs = path.resolve(this.projectDir, a.path);
        assetByKey.set(key(a.name), abs);
        assetByKey.set(key(path.stem(a.name)), abs);
      }
      const folders = [...project2.artFolders].sort((a, b) => Number(!!sets[a]) - Number(!!sets[b]));
      for (const folder of folders) {
        const set = sets[folder] || void 0;
        const own = set ? bySet.get(set) ?? bySet.set(set, /* @__PURE__ */ new Map()).get(set) : general;
        const dir = path.resolve(this.projectDir, folder);
        const entries = await api.listDir(dir, true).catch(() => []);
        for (const e of entries) {
          if (e.isDir || !isImageFile(e.name)) continue;
          const rel = path.relative(dir, e.path);
          files.push({ rel, path: e.path, set });
          for (const k of [rel, e.name, path.stem(e.name), rel.replace(/\.[^.\/]+$/, "")]) {
            const kk = key(k);
            if (!byKey.has(kk)) byKey.set(kk, e.path);
            if (!own.has(kk)) own.set(kk, e.path);
          }
        }
      }
      this.byKey = byKey;
      this.assetByKey = assetByKey;
      this.files = files;
      this.general = general;
      this.bySet = bySet;
      this.rev++;
    }
    /**
     * Returns an absolute path or null when nothing matches. With a set (a card's sheet tab) only that set's folders and
     * the folders with no set are searched, so two sets can have pictures with the same name.
     */
    lookup(ref, set) {
      const r = ref.trim();
      if (!r) return null;
      const k = key(r);
      const asset = this.assetByKey.get(k);
      if (asset) return asset;
      if (path.isAbsolute(r)) return r;
      const find = (m) => m.get(k) ?? m.get(key(path.basename(r))) ?? m.get(key(path.stem(r)));
      if (set && this.bySet.size) return this.bySet.get(set) && find(this.bySet.get(set)) || find(this.general) || null;
      return find(this.byKey) ?? null;
    }
    /** The pictures a card of this set can use. */
    filesFor(set) {
      return set && this.bySet.size ? this.files.filter((f) => !f.set || f.set === set) : this.files;
    }
    hasAsset(name) {
      return this.assetByKey.has(key(name));
    }
  };
  var cache = /* @__PURE__ */ new Map();
  var pending = /* @__PURE__ */ new Map();
  var failed = /* @__PURE__ */ new Set();
  var totalBytes = 0;
  var BUDGET = 900 * 1024 * 1024;
  async function decode(data, p) {
    const ext = path.extname(p).toLowerCase();
    const type = ext === ".svg" ? "image/svg+xml" : ext === ".png" ? "image/png" : ext === ".webp" ? "image/webp" : "image/jpeg";
    const blob = new Blob([data], { type });
    if (ext === ".svg") {
      const url = URL.createObjectURL(blob);
      try {
        const img = new Image();
        img.src = url;
        await img.decode();
        const w = img.naturalWidth || 1024;
        const h = img.naturalHeight || 1024;
        return await createImageBitmap(img, { resizeWidth: w * 2, resizeHeight: h * 2 });
      } finally {
        URL.revokeObjectURL(url);
      }
    }
    return createImageBitmap(blob);
  }
  function evict() {
    if (totalBytes <= BUDGET) return;
    const entries = [...cache.entries()].sort((a, b) => a[1].used - b[1].used);
    for (const [k, e] of entries) {
      if (totalBytes <= BUDGET * 0.8) break;
      if (performance.now() - e.used < 3e3) continue;
      cache.delete(k);
      totalBytes -= e.bytes;
      e.bmp.close();
    }
  }
  function getCachedImage(p) {
    const e = cache.get(p);
    if (!e) return null;
    e.used = performance.now();
    return e.bmp;
  }
  function loadImage(p) {
    const hit = getCachedImage(p);
    if (hit) return Promise.resolve(hit);
    if (failed.has(p)) return Promise.resolve(null);
    let pr = pending.get(p);
    if (!pr) {
      pr = api.readFile(p).then((d) => decode(d, p)).then((bmp) => {
        const bytes = bmp.width * bmp.height * 4;
        cache.set(p, { bmp, bytes, used: performance.now() });
        totalBytes += bytes;
        evict();
        return bmp;
      }).catch(() => {
        failed.add(p);
        return null;
      }).finally(() => pending.delete(p));
      pending.set(p, pr);
    }
    return pr;
  }

  // ../../affinity-card-automator/src/render/fonts.ts
  var registered = /* @__PURE__ */ new Map();
  function familyFromFileName(file) {
    return path.stem(file).replace(/[-_](Regular|Bold|Italic|BoldItalic|Medium|Light|SemiBold|Black|Thin|ExtraBold|VariableFont.*)$/i, "").replace(/[-_]+/g, " ").trim();
  }
  async function registerFonts(assets, projectDir) {
    for (const a of assets) {
      if (a.kind !== "font") continue;
      const abs = path.resolve(projectDir, a.path);
      const k = `${a.family}|${abs}`;
      if (registered.has(k)) continue;
      try {
        const data = await api.readFile(abs);
        const name = path.stem(a.path).toLowerCase();
        const descriptors = {};
        if (/bold|black|heavy/.test(name)) descriptors.weight = /black|heavy/.test(name) ? "900" : "700";
        else if (/semibold|demibold/.test(name)) descriptors.weight = "600";
        else if (/medium/.test(name)) descriptors.weight = "500";
        else if (/light/.test(name)) descriptors.weight = "300";
        if (/italic|oblique/.test(name)) descriptors.style = "italic";
        const face = new FontFace(a.family || familyFromFileName(a.path), data.slice().buffer, descriptors);
        await face.load();
        document.fonts.add(face);
        registered.set(k, face);
      } catch (e) {
        console.warn("Font failed to load", a.path, e);
      }
    }
  }
  function fontSpec(weight, italic, size, family) {
    const fam = /^(serif|sans-serif|monospace|cursive|fantasy)$/.test(family) ? family : `"${family.replace(/"/g, "")}"`;
    return `${italic ? "italic " : ""}${weight} ${size}px ${fam}, sans-serif`;
  }
  var ensured = /* @__PURE__ */ new Map();
  function ensureFont(family, weight, italic) {
    const spec = fontSpec(weight, italic, 40, family);
    let p = ensured.get(spec);
    if (!p) {
      p = document.fonts.load(spec).catch(() => null);
      ensured.set(spec, p);
    }
    return p;
  }

  // ../../affinity-card-automator/src/model/template-string.ts
  function contextFor(card, project2) {
    return { values: card?.values ?? {}, lookups: project2.lookups };
  }
  var norm = (s) => s.trim().toLowerCase();
  function getValue(name, ctx) {
    if (name in ctx.values) return ctx.values[name];
    const n = norm(name);
    for (const k of Object.keys(ctx.values)) if (norm(k) === n) return ctx.values[k];
    const lk = ctx.lookups.find((l) => norm(l.name) === n);
    if (lk) {
      const key2 = getValue(lk.keyField, ctx) ?? "";
      const hit = Object.entries(lk.map).find(([k]) => norm(k) === norm(key2));
      return hit ? hit[1] : lk.fallback;
    }
    return void 0;
  }
  function fillTemplate(src, ctx, unknown) {
    if (!src || src.indexOf("{") < 0) return src;
    return src.replace(/\{\{/g, "").replace(/\}\}/g, "").replace(/\{([^{}]+)\}/g, (_m, inner) => {
      const [rawName, ...mods] = inner.split("|");
      const name = rawName.trim();
      let v = getValue(name, ctx);
      if (v === void 0) {
        unknown?.add(name);
        v = "";
      }
      for (const mod of mods) {
        const m = mod.trim();
        if (m === "upper") v = v.toUpperCase();
        else if (m === "lower") v = v.toLowerCase();
        else if (m.startsWith("default:") && !v.trim()) v = m.slice(8);
      }
      return v;
    }).replace(/\u0001/g, "{").replace(/\u0002/g, "}");
  }
  function evalCondition(c, ctx) {
    const v = (getValue(c.field, ctx) ?? "").trim();
    const target = (c.value ?? "").trim();
    const list = target.split(",").map(norm).filter(Boolean);
    switch (c.op) {
      case "eq":
        return norm(v) === norm(target);
      case "neq":
        return norm(v) !== norm(target);
      case "in":
        return list.includes(norm(v));
      case "notIn":
        return !list.includes(norm(v));
      case "contains":
        return norm(v).includes(norm(target));
      case "empty":
        return v === "";
      case "notEmpty":
        return v !== "";
      case "gt":
        return parseFloat(v) > parseFloat(target);
      case "gte":
        return parseFloat(v) >= parseFloat(target);
      case "lt":
        return parseFloat(v) < parseFloat(target);
      case "lte":
        return parseFloat(v) <= parseFloat(target);
    }
    return true;
  }
  function evalConditions(cs, ctx) {
    if (!cs || cs.length === 0) return true;
    return cs.every((c) => evalCondition(c, ctx));
  }

  // ../../affinity-card-automator/src/render/text.ts
  function parseMarkup(src, hasIcon) {
    const pieces = [];
    const stack = [{ bold: false, italic: false, size: 1 }];
    let bold = false;
    let italic = false;
    const cur = () => {
      const top = stack[stack.length - 1];
      return { ...top, bold: top.bold || bold, italic: top.italic || italic };
    };
    let buf = "";
    const flush = () => {
      if (buf) pieces.push({ kind: "text", text: buf, style: cur() });
      buf = "";
    };
    const s = src.replace(/\r\n?/g, "\n").replace(/\\n/g, "\n");
    let i = 0;
    while (i < s.length) {
      const rest = s.slice(i);
      let m;
      if (rest.startsWith("**")) {
        flush();
        bold = !bold;
        i += 2;
      } else if (rest[0] === "*" && (italic || rest[1] !== " " && rest.indexOf("*", 1) > 0)) {
        flush();
        italic = !italic;
        i += 1;
      } else if (m = rest.match(/^<(b|i|color=([^>]+)|size=([\d.]+))>/i)) {
        flush();
        const top = { ...stack[stack.length - 1] };
        const tag = m[1].toLowerCase();
        if (tag === "b") top.bold = true;
        else if (tag === "i") top.italic = true;
        else if (m[2]) top.color = m[2].trim();
        else if (m[3]) top.size = top.size * (parseFloat(m[3]) || 1);
        stack.push(top);
        i += m[0].length;
      } else if (m = rest.match(/^<\/(b|i|color|size)>/i)) {
        flush();
        if (stack.length > 1) stack.pop();
        i += m[0].length;
      } else if ((m = rest.match(/^:([a-z0-9_\-]+):/i)) && hasIcon(m[1])) {
        flush();
        pieces.push({ kind: "icon", text: m[1], style: cur() });
        i += m[0].length;
      } else {
        buf += s[i];
        i += 1;
      }
    }
    flush();
    return pieces;
  }
  var measureCache = /* @__PURE__ */ new Map();
  function measure(ctx, font, text, spacing) {
    const k = font + "|" + spacing + "|" + text;
    let w = measureCache.get(k);
    if (w === void 0) {
      ctx.font = font;
      w = ctx.measureText(text).width;
      if (measureCache.size > 5e4) measureCache.clear();
      measureCache.set(k, w);
    }
    return w;
  }
  function tokenize(ctx, pieces, st, size) {
    const tokens = [];
    let word = null;
    const iconSize = (p) => size * p.style.size * (st.iconScale ?? 1);
    const pushWord = () => {
      if (word) tokens.push(word);
      word = null;
    };
    for (const p of pieces) {
      const font = fontSpec(p.style.bold ? Math.max(700, st.fontWeight) : st.fontWeight, p.style.italic || st.italic, size * p.style.size, st.fontFamily);
      if (p.kind === "icon") {
        word ??= { kind: "word", parts: [], width: 0 };
        const w = iconSize(p) * 1.05;
        word.parts.push({ piece: p, text: "", width: w, font });
        word.width += w;
        continue;
      }
      const text = st.uppercase ? p.text.toUpperCase() : p.text;
      for (const chunk of text.split(/(\n| +)/)) {
        if (!chunk) continue;
        if (chunk === "\n") {
          pushWord();
          tokens.push({ kind: "nl", parts: [], width: 0 });
        } else if (chunk[0] === " ") {
          pushWord();
          const w = measure(ctx, font, chunk, st.letterSpacing) + st.letterSpacing * chunk.length;
          tokens.push({ kind: "space", parts: [{ piece: p, text: chunk, width: w, font }], width: w });
        } else {
          word ??= { kind: "word", parts: [], width: 0 };
          const w = measure(ctx, font, chunk, st.letterSpacing) + st.letterSpacing * chunk.length;
          word.parts.push({ piece: p, text: chunk, width: w, font });
          word.width += w;
        }
      }
    }
    pushWord();
    return tokens;
  }
  function breakLines(ctx, tokens, maxW, size, st) {
    const lines = [];
    let line = { tokens: [], width: 0, maxSize: 1, hard: false };
    let broke = false;
    const commit = (hard) => {
      while (line.tokens.length && line.tokens[line.tokens.length - 1].kind === "space") {
        line.width -= line.tokens.pop().width;
      }
      line.hard = hard;
      lines.push(line);
      line = { tokens: [], width: 0, maxSize: 1, hard: false };
    };
    for (const t of tokens) {
      if (t.kind === "nl") {
        commit(true);
        continue;
      }
      if (t.kind === "space" && line.tokens.length === 0) continue;
      if (t.kind === "word" && line.width + t.width > maxW + 0.01 && line.tokens.length) commit(false);
      if (t.kind === "word" && t.width > maxW + 0.01) {
        broke = true;
        for (const part of t.parts) {
          let acc = "";
          for (const ch of part.text) {
            const w = measure(ctx, part.font, acc + ch, st.letterSpacing) + st.letterSpacing * (acc.length + 1);
            if (line.width + w > maxW && (acc || line.tokens.length)) {
              if (acc) {
                const aw = measure(ctx, part.font, acc, st.letterSpacing) + st.letterSpacing * acc.length;
                line.tokens.push({ kind: "word", parts: [{ ...part, text: acc, width: aw }], width: aw });
                line.width += aw;
              }
              commit(false);
              acc = "";
            }
            acc += ch;
          }
          if (acc) {
            const aw = measure(ctx, part.font, acc, st.letterSpacing) + st.letterSpacing * acc.length;
            line.tokens.push({ kind: "word", parts: [{ ...part, text: acc, width: aw }], width: aw });
            line.width += aw;
          }
        }
        continue;
      }
      line.tokens.push(t);
      line.width += t.width;
      for (const p of t.parts) line.maxSize = Math.max(line.maxSize, p.piece.style.size);
    }
    if (line.tokens.length || lines.length === 0) commit(true);
    return { lines, broke };
  }
  var spacedAt = (st, size) => st.letterSpacing && size !== st.fontSize && st.fontSize > 0 ? { ...st, letterSpacing: st.letterSpacing * size / st.fontSize } : st;
  function layoutAt(ctx, pieces, st0, size, w, h) {
    const st = spacedAt(st0, size);
    const tokens = tokenize(ctx, pieces, st, size);
    const noWrap = st.wrap === false;
    const { lines, broke } = breakLines(ctx, tokens, noWrap ? Infinity : w, size, st);
    const lineHs = lines.map((l) => size * l.maxSize * st.lineHeight);
    const total = lineHs.reduce((a, b) => a + b, 0);
    const wide = noWrap && lines.some((l) => l.width > w + 0.5);
    return { lines, lineHs, total, broke, fits: total <= h + 0.5 && !broke && !wide };
  }
  var layoutCache = /* @__PURE__ */ new Map();
  function layoutText(ctx, text, st, box, fit, minSize, hasIcon) {
    const cacheKey = JSON.stringify([text, st.fontFamily, st.fontSize, st.fontWeight, st.italic, st.lineHeight, st.letterSpacing, st.align, st.valign, st.uppercase, st.iconScale, st.wrap, box.w, box.h, fit, minSize]);
    const cached = layoutCache.get(cacheKey);
    if (cached) return cached;
    const pieces = parseMarkup(text, hasIcon);
    let size = st.fontSize;
    let res = layoutAt(ctx, pieces, st, size, box.w, box.h);
    if (fit === "shrink" && !res.fits && size > minSize) {
      let lo = Math.max(1, minSize);
      let hi = size;
      let best = layoutAt(ctx, pieces, st, lo, box.w, box.h);
      let bestSize = lo;
      if (best.fits) {
        for (let i = 0; i < 9 && hi - lo > 0.25; i++) {
          const mid = (lo + hi) / 2;
          const r = layoutAt(ctx, pieces, st, mid, box.w, box.h);
          if (r.fits) {
            lo = mid;
            best = r;
            bestSize = mid;
          } else hi = mid;
        }
      }
      res = best;
      size = bestSize;
    }
    const items = [];
    let y = st.valign === "top" ? 0 : st.valign === "bottom" ? box.h - res.total : (box.h - res.total) / 2;
    res.lines.forEach((line, li) => {
      const lh = res.lineHs[li];
      const fontPx = size * line.maxSize;
      const baseline = y + (lh - fontPx) / 2 + fontPx * 0.8;
      let x = 0;
      let extraPerSpace = 0;
      if (st.align === "center") x = (box.w - line.width) / 2;
      else if (st.align === "right") x = box.w - line.width;
      else if (st.align === "justify" && !line.hard) {
        const spaces = line.tokens.filter((t) => t.kind === "space").length;
        if (spaces) extraPerSpace = (box.w - line.width) / spaces;
      }
      for (const t of line.tokens) {
        if (t.kind === "space") {
          x += t.width + extraPerSpace;
          continue;
        }
        for (const p of t.parts) {
          if (p.piece.kind === "icon") {
            const isz = size * p.piece.style.size * (st.iconScale ?? 1);
            items.push({ x: x + isz * 0.025, y: baseline, text: "", style: p.piece.style, font: p.font, icon: p.piece.text, size: isz, width: p.width });
          } else {
            items.push({ x, y: baseline, text: p.text, style: p.piece.style, font: p.font, size: size * p.piece.style.size, width: p.width });
          }
          x += p.width;
        }
      }
      y += lh;
    });
    const out = { items, fontSize: size, letterSpacing: spacedAt(st, size).letterSpacing, overflow: !res.fits, height: res.total };
    if (layoutCache.size > 3e3) layoutCache.clear();
    layoutCache.set(cacheKey, out);
    return out;
  }

  // ../../affinity-card-automator/src/model/resolve.ts
  function templateForCard(project2, card) {
    const cardTemplates = project2.templates.filter((t) => t.kind === "card");
    if (card.templateId) {
      const t = cardTemplates.find((x) => x.id === card.templateId);
      if (t) return t;
    }
    const tf = project2.fields.find((f) => f.name.toLowerCase() === "template")?.name;
    const tv = tf ? templateKey(card.values[tf] ?? "") : "";
    if (tv) return cardTemplates.find((x) => templateKey(x.name) === tv);
    const ctx = contextFor(card, project2);
    for (const r of project2.rules) {
      if (r.when.length && evalConditions(r.when, ctx)) {
        const t = cardTemplates.find((x) => x.id === r.templateId);
        if (t) return t;
      }
    }
    if (tf) return void 0;
    return cardTemplates.find((t) => t.id === project2.defaultTemplateId) ?? cardTemplates[0];
  }
  var templateKey = (s) => s.trim().replace(/\s+/g, " ").toLowerCase();
  function artKey(el) {
    const m = /^\s*\{\s*([^{}|]+?)\s*\}\s*$/.exec(el.src);
    return m ? m[1].toLowerCase() : el.id;
  }

  // ../../affinity-card-automator/src/render/renderCard.ts
  function outputSize(t, o = {}) {
    const s = o.scale ?? 1;
    const bleed = o.bleed ?? true;
    const w = bleed ? t.width : t.width - 2 * t.bleed;
    const h = bleed ? t.height : t.height - 2 * t.bleed;
    return { w: Math.max(1, Math.round(w * s)), h: Math.max(1, Math.round(h * s)) };
  }
  function placeholderContext(project2) {
    const values = {};
    for (const f of project2.fields) values[f.name] = f.type === "image" ? "" : f.type === "select" ? f.options?.[0] ?? f.name : f.type === "number" ? "3" : f.name;
    return { values, lookups: project2.lookups };
  }
  function resolveColor(c, ctx) {
    if (!c) return "transparent";
    return fillTemplate(c, ctx).trim() || "transparent";
  }
  function makeFillStyle(g, fill, x, y, w, h, dc) {
    switch (fill.type) {
      case "none":
        return null;
      case "solid":
        return resolveColor(fill.color, dc);
      case "linear": {
        const a = (fill.angle - 90) * Math.PI / 180;
        const len = Math.abs(w * Math.cos(a)) + Math.abs(h * Math.sin(a));
        const cx = x + w / 2;
        const cy = y + h / 2;
        const dx = Math.cos(a) * len / 2;
        const dy = Math.sin(a) * len / 2;
        const grad = g.createLinearGradient(cx - dx, cy - dy, cx + dx, cy + dy);
        for (const s of fill.stops) safeStop(grad, s.offset, resolveColor(s.color, dc));
        return grad;
      }
      case "radial": {
        const cx = x + w / 2;
        const cy = y + h / 2;
        const grad = g.createRadialGradient(cx, cy, 0, cx, cy, Math.max(w, h) / 2);
        for (const s of fill.stops) safeStop(grad, s.offset, resolveColor(s.color, dc));
        return grad;
      }
    }
  }
  function safeStop(grad, off, color) {
    try {
      grad.addColorStop(Math.min(1, Math.max(0, off)), color);
    } catch {
      grad.addColorStop(Math.min(1, Math.max(0, off)), "transparent");
    }
  }
  function setFill(g, style) {
    g.fillStyle = "transparent";
    g.fillStyle = style;
  }
  function applyShadow(g, s, scale, dc) {
    if (!s) return;
    g.shadowColor = "transparent";
    g.shadowColor = resolveColor(s.color, dc);
    g.shadowBlur = s.blur * scale;
    g.shadowOffsetX = s.x * scale;
    g.shadowOffsetY = s.y * scale;
  }
  function clearShadow(g) {
    g.shadowColor = "transparent";
    g.shadowBlur = 0;
    g.shadowOffsetX = 0;
    g.shadowOffsetY = 0;
  }
  function shapePath(g, shape, x, y, w, h, r) {
    const p = g;
    switch (shape) {
      case "ellipse":
        p.ellipse(x + w / 2, y + h / 2, Math.abs(w / 2), Math.abs(h / 2), 0, 0, Math.PI * 2);
        break;
      case "hexagon":
        p.moveTo(x + w / 2, y);
        p.lineTo(x + w, y + h * 0.25);
        p.lineTo(x + w, y + h * 0.75);
        p.lineTo(x + w / 2, y + h);
        p.lineTo(x, y + h * 0.75);
        p.lineTo(x, y + h * 0.25);
        p.closePath();
        break;
      case "diamond":
        p.moveTo(x + w / 2, y);
        p.lineTo(x + w, y + h / 2);
        p.lineTo(x + w / 2, y + h);
        p.lineTo(x, y + h / 2);
        p.closePath();
        break;
      default:
        if (r > 0) p.roundRect(x, y, w, h, Math.min(r, Math.abs(w) / 2, Math.abs(h) / 2));
        else p.rect(x, y, w, h);
    }
  }
  function collect(t, env2, dc, out, depth = 0) {
    if (depth > 4) return;
    if (t.reference) out.refs.add("asset-id:" + t.reference.assetId);
    for (const el of t.elements) {
      if (!el.visible || !evalConditions(el.showIf, dc)) continue;
      if (el.type === "image") out.refs.add(fillTemplate(el.src, dc).trim());
      else if (el.type === "text") {
        out.fonts.add(JSON.stringify([el.fontFamily, el.fontWeight, el.italic]));
        out.fonts.add(JSON.stringify([el.fontFamily, Math.max(700, el.fontWeight), el.italic]));
        const txt = fillTemplate(el.text, dc);
        for (const m of txt.matchAll(/:([a-z0-9_\-]+):/gi)) out.icons.add(m[1]);
      } else if (el.type === "component") {
        const c = env2.project.templates.find((x) => x.id === el.componentId);
        if (c) collect(c, env2, dc, out, depth + 1);
      }
    }
  }
  async function prepare(t, env2, dc, set) {
    const out = { refs: /* @__PURE__ */ new Set(), fonts: /* @__PURE__ */ new Set(), icons: /* @__PURE__ */ new Set() };
    collect(t, env2, dc, out);
    const images = /* @__PURE__ */ new Map();
    const paths = /* @__PURE__ */ new Map();
    const jobs = [];
    const add = (ref, p) => {
      paths.set(ref, p);
      if (!p) {
        images.set(ref, null);
        return;
      }
      jobs.push(loadImage(p).then((b) => images.set(ref, b)));
    };
    for (const ref of out.refs) {
      if (!ref) continue;
      if (ref.startsWith("asset-id:")) {
        const a = env2.project.assets.find((x) => x.id === ref.slice(9));
        add(ref, a ? env2.index.lookup(a.name) : null);
      } else add(ref, env2.index.lookup(ref, set));
    }
    for (const icon of out.icons) {
      if (env2.index.hasAsset(icon)) add("icon:" + icon, env2.index.lookup(icon));
    }
    for (const f of out.fonts) {
      const [fam, w, it] = JSON.parse(f);
      jobs.push(ensureFont(fam, w, it));
    }
    await Promise.all(jobs);
    return { images, paths };
  }
  function drawImageFit(g, bmp, x, y, w, h, fit, fx = 0.5, fy = 0.5, adj) {
    const iw = bmp.width;
    const ih = bmp.height;
    const zoom = Math.max(0.05, adj?.zoom ?? 1);
    const mx = (adj?.x ?? 0) * w;
    const my = (adj?.y ?? 0) * h;
    if (fit === "fill") {
      const dw2 = w * zoom;
      const dh2 = h * zoom;
      return g.drawImage(bmp, x + (w - dw2) / 2 + mx, y + (h - dh2) / 2 + my, dw2, dh2);
    }
    const base = fit === "cover" ? Math.max(w / iw, h / ih) : Math.min(w / iw, h / ih);
    const bw = iw * base;
    const bh = ih * base;
    const cx = x + (w - bw) * (fit === "cover" ? fx : 0.5) + bw / 2;
    const cy = y + (h - bh) * (fit === "cover" ? fy : 0.5) + bh / 2;
    const dw = bw * zoom;
    const dh = bh * zoom;
    g.drawImage(bmp, cx - dw / 2 + mx, cy - dh / 2 + my, dw, dh);
  }
  function drawMissing(g, x, y, w, h, label, missingRef) {
    const grad = g.createLinearGradient(x, y, x + w, y + h);
    grad.addColorStop(0, "#2b2f3a");
    grad.addColorStop(1, "#16181e");
    g.fillStyle = grad;
    g.fillRect(x, y, w, h);
    g.save();
    g.globalAlpha *= 0.08;
    g.strokeStyle = "#ffffff";
    g.lineWidth = 2;
    const step = 28;
    g.beginPath();
    for (let i = -h; i < w; i += step) {
      g.moveTo(x + i, y + h);
      g.lineTo(x + i + h, y);
    }
    g.stroke();
    g.restore();
    const fs = Math.max(10, Math.min(w, h) / 12);
    g.fillStyle = missingRef ? "#ff8a7a" : "#8b93a5";
    g.font = fontSpec(600, false, fs, "Segoe UI");
    g.textAlign = "center";
    g.textBaseline = "middle";
    const msg = missingRef ? `Missing image: ${missingRef}` : label || "No artwork";
    g.fillText(msg, x + w / 2, y + h / 2, w * 0.9);
    g.textAlign = "left";
    g.textBaseline = "alphabetic";
  }
  function strokePath(g, s, dc) {
    if (!s || s.width <= 0) return;
    g.strokeStyle = "transparent";
    g.strokeStyle = resolveColor(s.color, dc);
    g.lineWidth = s.width;
    g.lineJoin = "round";
    g.stroke();
  }
  var linesOf = (lay, lineHeight) => Math.max(1, Math.round(lay.height / (lay.fontSize * lineHeight)));
  function grown(st, el) {
    const below = st.siblings?.find((e) => e.type === "text" && e.flowAfter?.id === el.id && e.id !== el.id);
    if (!below) return el;
    const bottom = below.y + below.h;
    return bottom > el.y + el.h ? { ...el, h: bottom - el.y } : el;
  }
  function textEnd(st, el, hasIcon, depth = 0) {
    if (!el.visible || !evalConditions(el.showIf, st.dc)) return null;
    const raw = fillTemplate(el.text, st.dc);
    if (!raw.trim()) return null;
    const e = depth < 4 ? flowed(st, el, hasIcon, depth + 1) : grown(st, el);
    if (!e) return null;
    const pad = e.padding ?? 0;
    const box = { w: Math.max(1, e.w - 2 * pad), h: Math.max(1, e.h - 2 * pad) };
    const lay = layoutText(st.g, raw, e, box, e.fit, e.minFontSize, hasIcon);
    const top = e.valign === "top" ? 0 : e.valign === "bottom" ? box.h - lay.height : (box.h - lay.height) / 2;
    return { bottom: e.y + pad + top + lay.height, lines: linesOf(lay, e.lineHeight) };
  }
  var HIDE_AFTER_LINES = 3;
  function flowed(st, el, hasIcon, depth = 0) {
    const f = el.flowAfter;
    const above = f && st.siblings?.find((e) => e.id === f.id && e.type === "text");
    if (!above || above.id === el.id) return grown(st, el);
    const end = textEnd(st, above, hasIcon, depth);
    if (end === null) return { ...el, fit: "none" };
    const hideAt = f.hideAfterLines ?? HIDE_AFTER_LINES;
    if (hideAt > 0 && end.lines >= hideAt) return null;
    const bottom = el.y + el.h;
    const top = Math.max(el.y, end.bottom + f.gap);
    const raw = fillTemplate(el.text, st.dc);
    const pad = el.padding ?? 0;
    const lay = layoutText(st.g, raw, el, { w: Math.max(1, el.w - 2 * pad), h: 1e6 }, "none", el.fontSize, hasIcon);
    if (top + 2 * pad + lay.height > bottom + 0.5) return null;
    return { ...el, y: top, h: bottom - top, fit: "none" };
  }
  function drawElement(st, el) {
    const { g, dc } = st;
    if (!el.visible || !evalConditions(el.showIf, dc)) return;
    if (st.opts.only && el.id !== st.opts.only && st.depth === 0) return;
    g.save();
    g.globalAlpha *= el.opacity ?? 1;
    if (el.blend && el.blend !== "source-over") g.globalCompositeOperation = el.blend;
    if (el.filter) g.filter = el.filter;
    if (el.rotation) {
      const cx = el.x + el.w / 2;
      const cy = el.y + el.h / 2;
      g.translate(cx, cy);
      g.rotate(el.rotation * Math.PI / 180);
      g.translate(-cx, -cy);
    }
    try {
      switch (el.type) {
        case "shape": {
          g.beginPath();
          shapePath(g, el.shape, el.x, el.y, el.w, el.h, el.radius);
          const fs = makeFillStyle(g, el.fill, el.x, el.y, el.w, el.h, dc);
          applyShadow(g, el.shadow, st.scale, dc);
          if (fs) {
            setFill(g, fs);
            g.fill();
            clearShadow(g);
          }
          strokePath(g, el.stroke, dc);
          break;
        }
        case "image": {
          const ref = fillTemplate(el.src, dc).trim();
          const bmp = ref ? st.prep.images.get(ref) ?? null : null;
          const path2 = new Path2D();
          shapePath(path2, "rect", el.x, el.y, el.w, el.h, el.radius);
          if (el.shadow) {
            applyShadow(g, el.shadow, st.scale, dc);
            g.fillStyle = "#000";
            g.fill(path2);
            clearShadow(g);
          }
          g.save();
          g.clip(path2);
          if (bmp) {
            try {
              drawImageFit(g, bmp, el.x, el.y, el.w, el.h, el.fit, el.focusX, el.focusY, st.card?.art?.[artKey(el)]);
            } catch {
              drawMissing(g, el.x, el.y, el.w, el.h, "", ref);
            }
          } else {
            if (ref) st.opts.issues?.push({ cardId: st.cardId, severity: "error", kind: "missing-art", message: `Image not found: "${ref}" (${el.name})` });
            if (!st.opts.placeholderMode || ref) drawMissing(g, el.x, el.y, el.w, el.h, fillTemplate(el.placeholderLabel ?? "", dc), ref);
            else drawMissing(g, el.x, el.y, el.w, el.h, el.src || "Image", "");
          }
          g.restore();
          if (el.stroke) {
            g.beginPath();
            shapePath(g, "rect", el.x, el.y, el.w, el.h, el.radius);
            strokePath(g, el.stroke, dc);
          }
          break;
        }
        case "text": {
          const raw = fillTemplate(el.text, dc);
          if (!raw.trim()) break;
          const hasIcon = (n) => st.prep.images.has("icon:" + n) && !!st.prep.images.get("icon:" + n);
          const tx = flowed(st, el, hasIcon);
          if (!tx) break;
          const pad = tx.padding ?? 0;
          const lay = layoutText(g, raw, tx, { w: Math.max(1, tx.w - 2 * pad), h: Math.max(1, tx.h - 2 * pad) }, tx.fit, tx.minFontSize, hasIcon);
          if (lay.overflow) st.opts.issues?.push({ cardId: st.cardId, severity: "warning", kind: "overflow", message: `Text doesn't fit in "${tx.name}"` });
          const ox = tx.x + pad;
          const oy = tx.y + pad;
          const color = resolveColor(tx.color, dc);
          if ("letterSpacing" in g) g.letterSpacing = `${lay.letterSpacing || 0}px`;
          g.textBaseline = "alphabetic";
          g.textAlign = "left";
          const passes = tx.stroke && tx.stroke.width > 0 ? ["stroke", "fill"] : ["fill"];
          passes.forEach((pass, pi) => {
            if (pi === 0) applyShadow(g, tx.shadow, st.scale, dc);
            else clearShadow(g);
            for (const it of lay.items) {
              if (it.icon) {
                if (pass !== "fill" && passes.length > 1) continue;
                const bmp = st.prep.images.get("icon:" + it.icon);
                if (bmp) {
                  const s = it.size;
                  try {
                    g.drawImage(bmp, ox + it.x, oy + it.y - s * 0.82, s, s * (bmp.height / bmp.width));
                  } catch {
                  }
                }
                continue;
              }
              g.font = it.font;
              if (pass === "stroke") {
                g.strokeStyle = resolveColor(tx.stroke.color, dc);
                g.lineWidth = tx.stroke.width * 2;
                g.lineJoin = "round";
                g.miterLimit = 2;
                g.strokeText(it.text, ox + it.x, oy + it.y);
              } else {
                setFill(g, it.style.color ? resolveColor(it.style.color, dc) : color);
                g.fillText(it.text, ox + it.x, oy + it.y);
              }
            }
          });
          if ("letterSpacing" in g) g.letterSpacing = "0px";
          break;
        }
        case "component": {
          const comp = st.env.project.templates.find((t) => t.id === el.componentId);
          if (!comp || st.depth > 3) break;
          g.beginPath();
          g.rect(el.x, el.y, el.w, el.h);
          g.clip();
          g.translate(el.x, el.y);
          const sx = el.w / comp.width;
          const sy = el.h / comp.height;
          g.scale(sx, sy);
          drawTemplateBody({ ...st, depth: st.depth + 1, scale: st.scale * Math.min(sx, sy) }, comp);
          break;
        }
      }
    } finally {
      g.restore();
    }
  }
  function drawTemplateBody(st, t) {
    const { g } = st;
    if (!st.opts.noBackground && !(st.opts.only && st.depth === 0)) {
      const bg = makeFillStyle(g, t.background, 0, 0, t.width, t.height, st.dc);
      if (bg) {
        setFill(g, bg);
        g.fillRect(0, 0, t.width, t.height);
      }
    }
    const inner = { ...st, siblings: t.elements };
    for (const el of t.elements) drawElement(inner, el);
  }
  async function renderCard(g, template, card, env2, opts = {}) {
    const dc = opts.placeholderMode || !card ? placeholderContext(env2.project) : contextFor(card, env2.project);
    const prep = await prepare(template, env2, dc, opts.placeholderMode ? void 0 : card?.sheet);
    drawPrepared(g, template, card, env2, opts, dc, prep);
  }
  function drawPrepared(g, template, card, env2, opts, dc, prep) {
    const scale = opts.scale ?? 1;
    const bleed = opts.bleed ?? true;
    g.save();
    g.setTransform(1, 0, 0, 1, 0, 0);
    g.clearRect(0, 0, g.canvas.width, g.canvas.height);
    g.scale(scale, scale);
    if (!bleed) g.translate(-template.bleed, -template.bleed);
    g.imageSmoothingEnabled = true;
    g.imageSmoothingQuality = "high";
    const st = { g, env: env2, dc, prep, scale, opts, cardId: card?.id ?? "", card, depth: 0 };
    drawTemplateBody(st, template);
    if (opts.reference && template.reference?.visible) {
      const bmp = prep.images.get("asset-id:" + template.reference.assetId);
      if (bmp) {
        g.globalAlpha = template.reference.opacity;
        g.drawImage(bmp, 0, 0, template.width, template.height);
        g.globalAlpha = 1;
      }
    }
    g.restore();
  }
  async function renderToCanvas(template, card, env2, opts = {}) {
    const { w, h } = outputSize(template, opts);
    const c = new OffscreenCanvas(w, h);
    const g = c.getContext("2d");
    await renderCard(g, template, card, env2, opts);
    return c;
  }
  async function canvasToBytes(c, type = "image/png", quality) {
    const blob = await c.convertToBlob({ type, quality });
    return new Uint8Array(await blob.arrayBuffer());
  }

  // ../../affinity-card-automator/src/model/art.ts
  var artNorm = (s) => s.toLowerCase().normalize("NFKD").replace(/[\u0300-\u036f]/g, "").replace(/[^a-z0-9]/g, "");
  function autoLinkArt(p, index) {
    const artField = p.fields.find((f) => f.type === "image")?.name;
    const nameField = p.fields.find((f) => f.name.toLowerCase() === "name")?.name;
    if (!artField || !nameField || !index?.files.length) return 0;
    const perSet = index.files.some((f) => f.set);
    const maps = /* @__PURE__ */ new Map();
    const mapFor = (set) => {
      const s = perSet ? set ?? "" : "";
      if (!maps.has(s)) {
        const m = /* @__PURE__ */ new Map();
        for (const f of [...index.files.filter((x) => s && x.set === s), ...index.files.filter((x) => !perSet || !x.set || !s)]) {
          const k = artNorm(f.rel.replace(/^.*[\\/]/, "").replace(/\.[^.]+$/, ""));
          if (k && !m.has(k)) m.set(k, f.rel.replace(/\\/g, "/"));
        }
        maps.set(s, m);
      }
      return maps.get(s);
    };
    let n = 0;
    for (const c of p.cards) {
      const cur = (c.values[artField] ?? "").trim();
      if (cur && index.lookup(cur, c.sheet)) continue;
      const hit = mapFor(c.sheet).get(artNorm(c.values[nameField] ?? ""));
      if (hit && hit !== cur) {
        c.values[artField] = hit;
        n++;
      }
    }
    return n;
  }

  // ../tools/studio_sync/render-entry.ts
  var project;
  var env;
  async function open(file) {
    project = normalizeProject(JSON.parse(await api.readText(file)));
    const index = new ImageIndex(path.dirname(file));
    await index.build(project);
    await registerFonts(project.assets, path.dirname(file));
    autoLinkArt(project, index);
    env = { project, index };
    return project.cards.map((c) => ({ id: c.id, values: c.values, sheet: c.sheet ?? "", template: !!templateForCard(project, c) }));
  }
  async function render(id) {
    const card = project.cards.find((c2) => c2.id === id);
    const tpl = templateForCard(project, card);
    if (!tpl) return null;
    const c = await renderToCanvas(tpl, card, env, { scale: 1, bleed: false });
    const bytes = await canvasToBytes(c, "image/png");
    let s = "";
    for (let i = 0; i < bytes.length; i += 32768) s += String.fromCharCode(...bytes.subarray(i, i + 32768));
    return btoa(s);
  }
  window.studioRender = { open, render };
})();
