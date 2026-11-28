# -*- coding: utf-8 -*-
import ast
from lib import aadecode
from lib import jsunpack
from core import support, httptools
from platformcode import logger, config


def _safe_eval_str_expr(expr, env):
    """Evaluate restricted string concatenation / literal expressions without eval()."""
    if not expr:
        return ""
    tree = ast.parse(expr.strip(), mode="eval")

    def _eval(node):
        if isinstance(node, ast.Expression):
            return _eval(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            return node.value
        if hasattr(ast, "Str") and isinstance(node, ast.Str):
            return node.s
        if isinstance(node, ast.Name):
            if node.id not in env:
                raise ValueError("Unknown variable in expression: %s" % node.id)
            return env[node.id]
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
            return str(_eval(node.left)) + str(_eval(node.right))
        raise ValueError("Unsupported AST node in userload expression")

    return _eval(tree)


def test_video_exists(page_url):
    global data
    logger.debug('page url=', page_url)
    response = httptools.downloadpage(page_url)

    if response.code == 404:
        return False, config.get_localized_string(70449) % 'Userload'
    else:
        data = response.data
    return True, ""


def get_video_url(page_url, premium=False, user="", password="", video_password=""):
    global data
    logger.debug("URL", page_url)
    video_urls = []
    packed = support.match(data, patron=r"(eval\(function\(p,a,c,k,e,d\).*?)\s*<").match
    unpack = jsunpack.unpack(packed)
    js_vars = {}
    for m in support.match(unpack, patron=r'var (\w+)="([^"]+)').matches:
        js_vars[m[0]] = m[1]

    videojs = httptools.downloadpage('https://userload.co/api/assets/userload/js/videojs.js').data
    videojs_decoded = aadecode.decode(videojs)
    post = _safe_eval_str_expr(support.match(videojs_decoded, patron=r"t.send\(([^\)]+)").match, js_vars)
    logger.debug(post)
    url = support.match('https://userload.co/api/request/', post=post, patron=r'([^\s\r\n]+)').match
    if url:
        video_urls.append(["{} [Userload]".format(url.split('.')[-1]), url])

    return video_urls