"""Prefix every rule of a prototype page's stylesheet with its screen's class, so the pages' styles don't collide in one app."""
import re, sys

def split_blocks(css):
    out, i, n = [], 0, len(css)
    while i < n:
        j = css.find('{', i)
        if j < 0: break
        head = css[i:j].strip(); depth = 1; k = j + 1
        while depth and k < n:
            if css[k] == '{': depth += 1
            elif css[k] == '}': depth -= 1
            k += 1
        out.append((head, css[j + 1:k - 1])); i = k
    return out

def scope(css, pre):
    css = re.sub(r'/\*.*?\*/', '', css, flags=re.S)
    res = []
    for head, body in split_blocks(css):
        if head.startswith('@media') or head.startswith('@supports'): res.append(f'{head} {{\n{scope(body, pre)}\n}}')
        elif head.startswith('@'): res.append(f'{head} {{{body}}}')
        else:
            sels = []
            for s in head.split(','):
                s = s.strip()
                if s.startswith(pre): sels.append(s)
                elif re.match(r'^(body|html|:root)\b', s): sels.append(re.sub(r'^(body|html|:root)', pre, s))
                else: sels.append(f'{pre} {s}')
            res.append(f'{", ".join(sels)} {{{body}}}')
    return '\n'.join(res)

src, pre, dst = sys.argv[1:4]
open(dst, 'w').write(scope(open(src).read(), pre) + '\n')
