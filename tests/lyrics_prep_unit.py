"""Lyrics preparation (karastrum/lyrics_prep.py): cleaning real YouTube descriptions down to the lyric lines,
locating every line in a (synthetic) ASR transcript and arranging them in sung order with repeats, naming
sections, the ASR unit stream and the end-to-end arrange_lyrics(). No models, no network, about a second.

    python tests/lyrics_prep_unit.py

The ASR transcripts here are built from the lyric lines themselves ("clearly heard"), optionally with
homophone / random-character errors, so the checks test behaviour that must hold whatever the exact
thresholds of the alignment are.
"""
from __future__ import annotations

import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from karastrum.align import CJK_RE, norm_unit, unit_similarity  # noqa: E402
from karastrum.lyrics_prep import (_retime, _units, arrange_lines, arrange_lyrics, arrangement_report,  # noqa: E402
                                   asr_unit_stream, build_lyrics_txt, clean_lyrics, extract_language,
                                   label_sections, name_sections)

fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  ({detail})" if detail and not cond else ""))
    if not cond:
        fails.append(name)


def quiet(*_a, **_k):
    pass


# Real YouTube descriptions (title, description) copied from library/<id>/meta.json
DESC = {
    'HVidfvRPjyo': (
        '神的孩子啊',
        '神的孩子啊\n'
        '\n'
        '創作於2015/12/8\n'
        '\n'
        '詞曲：馬賀\n'
        '伴奏：馬箏\n'
        '\n'
        '歌詞：\n'
        '\n'
        '神的孩子啊 神的孩子啊\n'
        '\n'
        '不要哭 不要驚慌\n'
        '\n'
        '祂都知道啊 祂也心疼啊\n'
        '\n'
        '讓祂擦去 祢破碎的傷\n'
        '\n'
        '神的孩子啊 祢不要懼怕\n'
        '\n'
        '人生道路 不全是憂傷\n'
        '\n'
        '讓祂牽引你 穿越死蔭谷\n'
        '\n'
        '邁向前方，尋找亮光\n'
        '\n'
        '祂將保護你 不受惡者侵擾 \n'
        '\n'
        '祂將帶領你 走出埃及曠野\n'
        '\n'
        '祂將陪你前行 保護著你\n'
        '\n'
        '你要與耶和華祂同行\n'
        '\n'
        '創作動機：\n'
        '\n'
        '高中生活中也會有低落無助的時候，記得有一陣子我正陷入這樣的光景中，然而有一天的早晨我在睡夢似乎聽見上帝在對我說話，安慰我，祂對我說：我的孩子啊，我的孩子啊，不要哭，不要驚慌，祂都知道我的憂傷，祂將陪我走出困境，於是我便在感動中寫出了這首歌，我感謝神，因著祢的愛，我得以完全，在祢的翅膀蔭下，有祢的安慰、陪伴，得到力量，阿們！'),
    'WlGLJIbbzZU': (
        '【祢的創造 / Your Creation】(Acoustic Live) Music Video - 約書亞樂團 ft. 何彥臻、趙治德',
        '#歡迎追蹤並且分享我們的音樂  #Acoustic #祢的創造\n'
        '\n'
        '祢的創造 / Your Creation\n'
        '詞 / 曲 曹之懿、蔡依純、張全佑\n'
        'English lyrics translated by Joy Sung\n'
        '\n'
        'Verse1\n'
        '聽海浪唱著 \n'
        'Hear the ocean singing\n'
        '看夕陽說著 \n'
        'Watch the sunset telling\n'
        '祢的美 \n'
        'Of Your beauty\n'
        '就算一個人也可以和祢約約會\n'
        'I love it when we get to spend time,just You and I\n'
        '\n'
        '城市的喧囂 \n'
        'City life is buzzing\n'
        '夜景的美好\n'
        'Wonders of the evening\n'
        '祢陪我 \n'
        'You’re with me\n'
        '看我最愛的電影也陪我唱唱歌\n'
        'I watch my favorite movie and sing together with You\n'
        '\n'
        'Pre-Chorus\n'
        '在我裡面的\n'
        'This life that’s within me \n'
        '也住在永恆裡\n'
        'Lives in all eternity\n'
        ' \n'
        'Chorus1\n'
        '祢創造各有不同\n'
        'Your creation is boundless\n'
        '每個行星都走在\n'
        'Every shining star travels\n'
        '祢的道路中\n'
        'The path You set\n'
        '\n'
        '祢創造各有不同\n'
        'Your creation is boundless\n'
        '孔雀熱帶魚 還有毛毛蟲\n'
        'Pretty rainbow fish and caterpillars too\n'
        '都是特別的顏色\n'
        'Each with their special colors\n'
        ' \n'
        'Bridge\n'
        '亙古以來直到永久\n'
        'From ages past to eternity\n'
        '愛的蔓延沒停止過\n'
        'The heart of love has never skipped a beat \n'
        '\n'
        'Chorus2\n'
        '祢造我們 各有不同\n'
        'You created us each unique\n'
        '個性長相高矮和胖瘦\n'
        'Our looks, to who we are, every part\n'
        '讓我們和祢手牽手\n'
        'Together we’ll walk hand in hand\n'
        '再回到\n'
        'Turn back to\n'
        '最初伊甸園般和祢親密的時候\n'
        'The beginning when we first met in Eden\n'
        '\n'
        '製作人 Producer：劉淑莉 Lily Liu\n'
        '編曲 Arrangement：劉淑莉 Lily Liu、孫立衡 Peter Sun、洪德耀 Derek Hung\n'
        '演唱 Singer：趙治德 Samuel Chao、何彥臻 Franny Ho\n'
        '鍵盤 Keyboard：劉淑莉 Lily Liu\n'
        '吉他 Guitar：孫立衡 Peter Sun\n'
        '鼓 Drum：洪德耀 Derek Hung\n'
        '和聲編寫 Choir Arrangement：趙治德 Samuel Chao、何彥臻 Franny Ho\n'
        '剪輯 Editing Engineer：劉淑莉 Lily Liu\n'
        '錄音Recording Engineer：蔣孟平 Benjamin Chiang\n'
        '器材架設協助 Recording gear setting assistance：吳昭宏 Paul Wu\n'
        '混音及母帶處理 Mixing & Mastering Engineer：孫立衡 Peter Sun\n'
        '現場影像拍攝：張正杰Chang Cheng Chieh 、Asia for JESUS 國度豐收協會公關媒體部\n'
        '影像後製：張正杰Chang Cheng Chieh\n'
        '梳化Makeup：新娘秘書Miss Nini\n'
        '-\n'
        '這裡可以找到我們！\n'
        'YouTube▶http://bit.ly/2Gt2V0O\n'
        'iTunes▶https://apple.co/2GqQiTE\n'
        'Apple Music▶https://apple.co/2GrdocM\n'
        'Spotify▶https://spoti.fi/2GtdPni\n'
        'KKBOX▶http://bit.ly/2GqrPOy\n'
        'My Music▶https://reurl.cc/0oonLo\n'
        'friDay音樂▶http://bit.ly/2GuMeSJ\n'
        '網易云音樂▶http://bit.ly/2GqWhI9\n'
        '蝦米音樂▶http://bit.ly/2GpRGWB\n'
        '-\n'
        '奉獻 Asia for JESUS/ 約書亞樂團事工\n'
        'https://goo.gl/5AAgQP\n'
        '\n'
        '聯繫約書亞樂團：\n'
        'https://www.joshua.com.tw/web/\n'
        '-\n'
        '約書亞購物商城：https://www.asiaforjesus.net/shop\n'
        '約書亞樂團官網：https://www.joshua.com.tw\n'
        '約書亞樂團臉書：https://www.facebook.com/joshuaband\n'
        '約書亞樂團instagram : https://www.instagram.com/joshua_band/\n'
        '約書亞樂團微博：https://www.weibo.com/joshuaband\n'
        '約書亞樂團微信：joshuaband'),
    'fUijjKO3lYU': (
        '【我們愛 (讓世界不一樣) We Will Love (We Can Make a Difference)】官方歌詞版MV (Official Lyrics MV) - 讚美之泉敬拜讚美 (13)',
        '官方敬拜卡拉OK版MV：https://www.youtube.com/watch?v=6fHQQqZwOWA&list=PLEY_M7xVVeAsV_8tBC3s7lNF3ku-33WFW&index=16\n'
        '專輯播放清單：https://www.youtube.com/playlist?list=PLEY_M7xVVeAsV_8tBC3s7lNF3ku-33WFW\n'
        '\n'
        '＊ Please turn on captions for English lyrics 英文字幕:請開啟字幕選項＊\n'
        '\n'
        '此影片為讚美之泉發行的敬拜歌詞MV。收錄於敬拜讚美專輯 (13) 沙漠中的讚美 Praise in the Desert。讚美之泉網路商城亦提供實體及數位專輯/單曲/伴唱曲/歌譜購買。各大音樂串流平台也可取得所有讚美之泉出版歌曲。請使用正版支持讚美之泉音樂事工，您的慷慨奉獻也將幫助我們繼續推出原創敬拜歌曲。\n'
        '\n'
        '————————————————————\xad\xad———\xad\xad\n'
        '\n'
        '🎧 讚美之泉敬拜讚美專輯 (13) 沙漠中的讚美 Praise in the Desert\n'
        '各大音樂平台現已上架：\n'
        'iTunes + Apple Music: https://apple.co/2Vffvbk\n'
        'Kkbox: https://kkbox.fm/ua42r0 \n'
        'Spotify: https://spoti.fi/3agLvjq\n'
        '\n'
        '🛍【國際商城】\n'
        '實體專輯&數位專輯：https://store.sop.org/product/pw13/\n'
        '(可購買單曲MP3/伴唱曲MP3/歌譜PDF/其他樂譜PDF)\n'
        '\n'
        '❤️奉獻讚美之泉音樂事工\n'
        'http://www.sop.org/donation\n'
        '\n'
        '————————————————————\xad\xad———\xad\xad\n'
        '\n'
        '我們愛 (讓世界不一樣) We Will Love (We Can Make a Difference)\n'
        '詞、曲：游智婷 Sandy Yu\n'
        '© 2008 Stream of Praise Music / BMI. CCLI # 5164400\n'
        '\n'
        '你和我 是天父愛的創造 \n'
        '每個人 有最美的夢想\n'
        '一路上彼此照亮 扶持擁抱\n'
        '我們的愛 讓世界不一樣\n'
        '\n'
        '我們愛 因神先愛我們\n'
        '雖你我不一樣 我們一路唱 \n'
        '走往祝福的方向\n'
        '\n'
        '我們愛 因神先愛我們\n'
        '心再堅強 也不要獨自飛翔\n'
        '只要微笑 只要原諒\n'
        '有你愛的地方 就是天堂\n'
        '\n'
        '————————————————————\xad\xad———\xad\xad\n'
        '\n'
        '合唱：陳琳 Tiffany Chen、張恆恩 Brook Chang、劉釗貝 Christine Liu、吳瑋庭 Tina Wu、鄭楷 Kevin Cheng、鄭懋柔 Tiffany M. Cheng、王唯權 Charlie Wang、張佩文 Penny Chang、游智婷 Sandy Yu、李德揚 Dan Li\n'
        '\n'
        '編曲：洪敬堯 Eric Hung\n'
        '\n'
        '————————————————————\xad\xad———\xad\xad\n'
        '\n'
        '【音樂製作 Music Production】\n'
        '\n'
        '[錄音 Recording] Stream of Praise Studio (Tustin, CA)\n'
        '錄音 Recording and Editing Engineer：游智婷 Sandy Yu / 林佳欣 Betty Lin / 周巽倩 Mary Chikagami Lee\n'
        '錄音協製 Studio Assistant：佟家瑋 Gary Tung /  蔡恩龢 Ivy Tsai\n'
        '混音 Mixing：鍾國泰 (白金錄音室 Platinum Studio, Taipei)\n'
        '母帶後期處理 Mastering：Christopher Taylor (Crossroad Studios, CA)\n'
        '\n'
        '官方歌詞版MV製作 Lyrics MV made by：黃雨喬 Joe Huang\n'
        '\n'
        '————————————————————\xad\xad———\xad\xad\n'
        '\n'
        '— 更多讚美之泉相關資訊 More Information —\n'
        '\n'
        '【讚美之泉官網 Official Website】http://www.sop.org\n'
        '【讚美之泉國際商城 International Online Store】http://store.sop.org\n'
        '【讚美之泉台灣商城 Taiwan Online Store】http://storetw.sop.org\n'
        '【讚美之泉香港商城 Hong Kong Online Store】http://storehk.sop.org\n'
        '【讚美之泉FB Facebook】https://www.facebook.com/StreamOfPraise\n'
        '【讚美之泉IG Instagram】https://instagram.com/stream_of_praise\n'
        '\n'
        '#讚美之泉歌詞MV #我們愛(讓世界不一樣) #讚美之泉第13張敬拜讚美專輯'),
    'jHpqPOc9TCA': (
        "【是祢的愛 It's Your Love】官方歌詞版MV (Official Lyrics MV) - 讚美之泉敬拜讚美 (18)",
        '官方敬拜卡拉OK版MV：https://www.youtube.com/watch?v=mRIazatbgvo&list=PLEY_M7xVVeAvcKPemsjneNmHcRN3AixBS&index=33\n'
        '專輯播放清單：https://www.youtube.com/playlist?list=PLEY_M7xVVeAvcKPemsjneNmHcRN3AixBS\n'
        '\n'
        '＊ Please turn on captions for English lyrics 英文字幕:請開啟字幕選項＊\n'
        '\n'
        '此影片為讚美之泉發行的敬拜歌詞MV。收錄於敬拜讚美專輯 (18) 從心合一 Unity。讚美之泉網路商城亦提供實體及數位專輯/單曲/伴唱曲/歌譜購買。各大音樂串流平台也可取得所有讚美之泉出版歌曲。請使用正版支持讚美之泉音樂事工，您的慷慨奉獻也將幫助我們繼續推出原創敬拜歌曲。\n'
        '\n'
        '————————————————————\xad\xad———\xad\xad\n'
        '\n'
        '🎧 讚美之泉敬拜讚美專輯 (18) 從心合一 Unity\n'
        '各大音樂平台現已上架：\n'
        'iTunes + Apple Music: https://apple.co/3csH0nC\n'
        'Kkbox: https://kkbox.fm/ta49JK\n'
        'Spotify: https://spoti.fi/2VQ67tV\n'
        '\n'
        '🛍【國際商城】\n'
        '實體專輯&數位專輯：https://store.sop.org/product/pw18/\n'
        '(可購買單曲MP3/伴唱曲MP3/歌譜PDF/其他樂譜PDF)\n'
        '\n'
        '❤️奉獻讚美之泉音樂事工\n'
        'http://www.sop.org/donation\n'
        '\n'
        '————————————————————\xad\xad———\xad\xad\n'
        '\n'
        "是祢的愛 It's Your Love\n"
        '詞、曲：張恆恩 Brook Chang\n'
        '© 2013 Stream of Praise Music / BMI. CCLI # 6630768\n'
        '\n'
        '[Verse]\n'
        '多麼豐富無條件的愛\n'
        '無法測度一直都存在\n'
        '這就是耶穌祢的愛\n'
        '陪伴我永不離開\n'
        '心不再寂寞   因為我是祢最愛\n'
        '\n'
        '[Chorus]\n'
        '祢的愛   高過星宿海洋\n'
        '祢的愛   大過我所想像\n'
        '祢對我的愛   永遠都不會更改\n'
        '\n'
        '祢的愛   勝過黑暗死亡\n'
        '祢的愛   溫暖就像太陽\n'
        '祢對我的愛   不會因時間更改\n'
        '這是祢的愛\n'
        '\n'
        '[Bridge]\n'
        '不管是現在的事   還是那將來的事\n'
        '都不能隔絕祢對我的愛   \n'
        '不管是現在的事   還是那將來的事\n'
        '都不能隔絕祢的愛  \n'
        '\n'
        '————————————————————\xad\xad———\xad\xad\n'
        '\n'
        '鍵盤：曾祥怡 Grace Tseng、蔡恩龢 Ivy Tsai\n'
        '木吉他：鄧碩恩 James Teng\n'
        '電吉他：佟家瑋 Gary Tung、陳麒安 Andy Chen\n'
        '貝斯：陳彥宏 Bruce Chen\n'
        '鼓：鄧碩恩 James Teng\n'
        '\n'
        '重唱：余盈盈 Sarah Yu、羅希 Xi Luo、周雯心 Joan Chou、張佩文 Penny Chang\n'
        '\n'
        '混音 Mixing：鍾國泰 (白金錄音室 Platinum Studio, Taipei)\n'
        '母帶後期處理 Mastering：鍾國泰 (白金錄音室 Platinum Studio, Taipei)\n'
        '\n'
        '官方歌詞版MV製作 Lyrics MV made by：林佳欣 Betty Lin\n'
        '\n'
        '————————————————————\xad\xad———\xad\xad\n'
        '\n'
        '— 更多讚美之泉相關資訊 More Information —\n'
        '\n'
        '【讚美之泉官網 Official Website】http://www.sop.org\n'
        '【讚美之泉國際商城 International Online Store】http://store.sop.org\n'
        '【讚美之泉台灣商城 Taiwan Online Store】http://storetw.sop.org\n'
        '【讚美之泉香港商城 Hong Kong Online Store】http://storehk.sop.org\n'
        '【讚美之泉FB Facebook】https://www.facebook.com/StreamOfPraise\n'
        '【讚美之泉IG Instagram】https://instagram.com/stream_of_praise\n'
        '\n'
        '#讚美之泉歌詞MV #是祢的愛 #讚美之泉第18張敬拜讚美專輯'),
    'sEqW0BXLX9A': (
        '溫暖好聽~《耶穌他愛你 所以有聖誕節》祝朋友聖誕快樂',
        '點擊下方連結免費下載歌譜，一起在聖誕節傳唱愛的好消息!\n'
        'https://drive.google.com/file/d/1TzB_DaSS7J0dbEl4av9dA00mCsv4wEfD/view?usp=sharing\n'
        '\n'
        '小時光樂團《耶穌他愛你 所以有聖誕節》\n'
        '\n'
        '曲:顏璽軒/林德霖\n'
        '詞:顏璽軒/陳意馨/劉怡芳\n'
        '編曲:張子堅/謝杰\n'
        '製作人:謝杰\n'
        '\n'
        '耶穌他愛你  所以他願意\n'
        '從天上為你降生小小馬槽裡\n'
        '耶穌他愛你  所以他願意   \n'
        '為我們帶來盼望平安的消息\n'
        '耶穌他愛你   所以他願意\n'
        '代替你我的罪獻上他自己\n'
        '耶穌他愛你   所以有聖誕節\n'
        '他要把愛的禮物送給你\n'
        '\n'
        '叮叮噹 叮叮噹 鈴聲多響亮\n'
        '你看他呀不避風霜 面容多麼慈祥\n'
        '叮叮噹 叮叮噹 鈴聲多響亮\n'
        '他給我們帶來幸福 大家喜洋洋\n'
        '\n'
        '歡迎追蹤，\n'
        '每天陪你一起禱告、一起親近神\n'
        '禱告時光FaceBook : https://ppt.cc/foQc7x\n'
        '晚安好好睡FaceBook : http://t.cn/EhCbcNi\n'
        '追蹤Instagram : https://lihi.cc/WHrbn'),
}


def is_subsequence(want, got):
    it = iter(got)
    return all(any(w == g for g in it) for w in want)


def stanza_groups(out):
    """[[line, ...], ...] grouped by stanza id, in order."""
    groups, last = [], None
    for o in out:
        if o["stanza"] != last:
            groups.append([])
            last = o["stanza"]
        groups[-1].append(o["line"])
    return groups


def sections_of(out):
    """[(section, [line, ...]), ...] per stanza, in order."""
    res, last = [], None
    for o in out:
        if o["stanza"] != last:
            res.append((o["section"], []))
            last = o["stanza"]
        res[-1][1].append(o["line"])
    return res


def check_kept(tag, out, want, allow_extra=()):
    got = [o["line"] for o in out]
    check(f"clean {tag}: every lyric line kept, in order", is_subsequence(want, got),
          f"missing {[w for w in want if w not in got]}")
    extra = [g for g in got if g not in want and g not in allow_extra]
    check(f"clean {tag}: nothing but lyric lines kept", not extra, f"extra {extra}")


# ================================================================== 1. clean_lyrics on real descriptions
# ---- HVidfvRPjyo: credits, "歌詞：", a date line, a prose paragraph after 創作動機： all go
title, desc = DESC["HVidfvRPjyo"]
lang, out = clean_lyrics(desc, "auto", title)
HV = ["神的孩子啊 神的孩子啊", "不要哭 不要驚慌", "祂都知道啊 祂也心疼啊", "讓祂擦去 祢破碎的傷",
      "神的孩子啊 祢不要懼怕", "人生道路 不全是憂傷", "讓祂牽引你 穿越死蔭谷", "邁向前方，尋找亮光",
      "祂將保護你 不受惡者侵擾", "祂將帶領你 走出埃及曠野", "祂將陪你前行 保護著你", "你要與耶和華祂同行"]
check("clean HVidfvRPjyo: lang zh", lang == "zh", lang)
# the title on its own line (= the song title) may be kept or dropped
check_kept("HVidfvRPjyo", out, HV, allow_extra=("神的孩子啊",))
got = [o["line"] for o in out]
check("clean HVidfvRPjyo: no credit / date / prose", not any(
    k in g for g in got for k in ("馬賀", "馬箏", "2015", "歌詞", "創作", "高中生活", "阿們")), repr(got))
check("clean HVidfvRPjyo: the 12 lines are consecutive", got[-12:] == HV, repr(got))
check("clean HVidfvRPjyo: no headers -> section None", all(o["section"] is None for o in out))
# a blank line after EVERY line carries no stanza structure: the docstring of _regroup_single_line_stanzas
# promises groups of 4 lines per stanza
sizes = [len(g) for g in stanza_groups([o for o in out if o["line"] in HV])]
check("clean HVidfvRPjyo: one-line-per-paragraph text regrouped into stanzas of <= 4 lines",
      len(sizes) >= 3 and max(sizes) <= 4, f"stanza sizes {sizes}")

# ---- WlGLJIbbzZU: zh lyrics + interleaved English translation, bare headers, credits blocks
title, desc = DESC["WlGLJIbbzZU"]
lang, out = clean_lyrics(desc, "auto", title)
WL = [
    ("Verse 1", ["聽海浪唱著", "看夕陽說著", "祢的美", "就算一個人也可以和祢約約會"]),
    ("Verse 1", ["城市的喧囂", "夜景的美好", "祢陪我", "看我最愛的電影也陪我唱唱歌"]),
    ("Pre-Chorus", ["在我裡面的", "也住在永恆裡"]),
    ("Chorus 1", ["祢創造各有不同", "每個行星都走在", "祢的道路中"]),
    ("Chorus 1", ["祢創造各有不同", "孔雀熱帶魚 還有毛毛蟲", "都是特別的顏色"]),
    ("Bridge", ["亙古以來直到永久", "愛的蔓延沒停止過"]),
    ("Chorus 2", ["祢造我們 各有不同", "個性長相高矮和胖瘦", "讓我們和祢手牽手", "再回到", "最初伊甸園般和祢親密的時候"]),
]
WL_LINES = [l for _, ls in WL for l in ls]
check("clean WlGLJIbbzZU: lang zh", lang == "zh", lang)
check_kept("WlGLJIbbzZU", out, WL_LINES)
got = [o["line"] for o in out]
check("clean WlGLJIbbzZU: English translation lines dropped", not any(CJK_RE.search(g) is None for g in got),
      repr([g for g in got if not CJK_RE.search(g)]))
check("clean WlGLJIbbzZU: title / credits / production block dropped", not any(
    k in g for g in got for k in ("Your Creation", "曹之懿", "Joy Sung", "劉淑莉", "Producer", "張正杰", "Nini")),
    repr(got))
lyr = [o for o in out if o["line"] in WL_LINES]
check("clean WlGLJIbbzZU: bare headers -> sections and stanzas", sections_of(lyr) == WL, repr(sections_of(lyr)))
check("clean WlGLJIbbzZU: section names", list(dict.fromkeys(s for s, _ in sections_of(lyr))) ==
      ["Verse 1", "Pre-Chorus", "Chorus 1", "Bridge", "Chorus 2"])

# ---- fUijjKO3lYU: links, emoji shop lines, 詞、曲：, © ... CCLI # go; 11 lines in 3 stanzas stay
title, desc = DESC["fUijjKO3lYU"]
lang, out = clean_lyrics(desc, "auto", title)
FU = [["你和我 是天父愛的創造", "每個人 有最美的夢想", "一路上彼此照亮 扶持擁抱", "我們的愛 讓世界不一樣"],
      ["我們愛 因神先愛我們", "雖你我不一樣 我們一路唱", "走往祝福的方向"],
      ["我們愛 因神先愛我們", "心再堅強 也不要獨自飛翔", "只要微笑 只要原諒", "有你愛的地方 就是天堂"]]
check("clean fUijjKO3lYU: lang zh", lang == "zh", lang)
check_kept("fUijjKO3lYU", out, [l for s in FU for l in s])
got = [o["line"] for o in out]
check("clean fUijjKO3lYU: links / credits / rights dropped", not any(
    k in g for g in got for k in ("http", "游智婷", "CCLI", "©", "iTunes", "Spotify", "專輯", "商城")), repr(got))
lyr = [o for o in out if o["line"] in {l for s in FU for l in s}]
check("clean fUijjKO3lYU: stanzas", stanza_groups(lyr) == FU, repr(stanza_groups(lyr)))

# ---- jHpqPOc9TCA: [Verse] / [Chorus] / [Bridge] headers kept as sections
title, desc = DESC["jHpqPOc9TCA"]
lang, out = clean_lyrics(desc, "auto", title)
JH = [("Verse", ["多麼豐富無條件的愛", "無法測度一直都存在", "這就是耶穌祢的愛", "陪伴我永不離開", "心不再寂寞 因為我是祢最愛"]),
      ("Chorus", ["祢的愛 高過星宿海洋", "祢的愛 大過我所想像", "祢對我的愛 永遠都不會更改"]),
      ("Chorus", ["祢的愛 勝過黑暗死亡", "祢的愛 溫暖就像太陽", "祢對我的愛 不會因時間更改", "這是祢的愛"]),
      ("Bridge", ["不管是現在的事 還是那將來的事", "都不能隔絕祢對我的愛", "不管是現在的事 還是那將來的事", "都不能隔絕祢的愛"])]
JH_LINES = [l for _, ls in JH for l in ls]
check("clean jHpqPOc9TCA: lang zh", lang == "zh", lang)
check_kept("jHpqPOc9TCA", out, JH_LINES)
lyr = [o for o in out if o["section"] is not None]
check("clean jHpqPOc9TCA: [Verse]/[Chorus]/[Bridge] -> sections and stanzas", sections_of(lyr) == JH,
      repr(sections_of(lyr)))
check("clean jHpqPOc9TCA: spaces inside a line collapsed to one", "心不再寂寞 因為我是祢最愛" in [o["line"] for o in out])

# ---- sEqW0BXLX9A: the band + 《title》 line and the credits go, the lyric line equal to the title stays
title, desc = DESC["sEqW0BXLX9A"]
lang, out = clean_lyrics(desc, "auto", title)
SE = [["耶穌他愛你 所以他願意", "從天上為你降生小小馬槽裡", "耶穌他愛你 所以他願意", "為我們帶來盼望平安的消息",
       "耶穌他愛你 所以他願意", "代替你我的罪獻上他自己", "耶穌他愛你 所以有聖誕節", "他要把愛的禮物送給你"],
      ["叮叮噹 叮叮噹 鈴聲多響亮", "你看他呀不避風霜 面容多麼慈祥", "叮叮噹 叮叮噹 鈴聲多響亮", "他給我們帶來幸福 大家喜洋洋"]]
check("clean sEqW0BXLX9A: lang zh", lang == "zh", lang)
check_kept("sEqW0BXLX9A", out, [l for s in SE for l in s])
got = [o["line"] for o in out]
check("clean sEqW0BXLX9A: 小時光樂團《...》 line dropped", not any("小時光" in g for g in got), repr(got))
check("clean sEqW0BXLX9A: 曲:/詞:/編曲:/製作人: dropped", not any(
    k in g for g in got for k in ("顏璽軒", "林德霖", "張子堅", "謝杰")), repr(got))
check("clean sEqW0BXLX9A: lyric line equal to the title kept", "耶穌他愛你 所以有聖誕節" in got, repr(got))
lyr = [o for o in out if o["line"] in {l for s in SE for l in s}]
check("clean sEqW0BXLX9A: stanzas", stanza_groups(lyr) == SE, repr(stanza_groups(lyr)))

# ---- a description line repeating the video title verbatim is not a lyric line
_, out = clean_lyrics("溫暖好聽《祢的創造》\n\n聽海浪唱著\n看夕陽說著\n城市的喧囂\n", "auto", "溫暖好聽《祢的創造》")
check("clean: a line equal to the video title is dropped", [o["line"] for o in out] == ["聽海浪唱著", "看夕陽說著", "城市的喧囂"],
      repr([o["line"] for o in out]))
# ... nor is a 【song title】 line above the lyrics a [Section] header for every line after it
_, out = clean_lyrics("【祢的創造 Your Creation】\n\n聽海浪唱著\n看夕陽說著\n\n城市的喧囂\n夜景的美好\n", "zh",
                      "祢的創造 Your Creation (Live)")
check("clean: a 【song title】 line is not taken as a section header", [o["section"] for o in out] == [None] * 4,
      repr([o["section"] for o in out]))

# ---- lyric lines punctuated as sentences (two sung lines in one) are lyrics; the channel's prose is not
_, out = clean_lyrics("神啊我的心切慕祢，如鹿切慕溪水；\n惟有祢是我心所愛，我渴慕來敬拜祢。\n\n"
                      "歡迎留言，喜歡請點讚；請訂閱我們的頻道。\n", "zh")
check("clean: 惟有祢是我心所愛，我渴慕來敬拜祢。 kept, the 歡迎留言… prose dropped",
      [o["line"] for o in out] == ["神啊我的心切慕祢，如鹿切慕溪水；", "惟有祢是我心所愛，我渴慕來敬拜祢。"],
      repr([o["line"] for o in out]))

# ---- extract_language (compat wrapper): same lines, grouped per stanza with the section name
lang, st = extract_language(DESC["jHpqPOc9TCA"][1], "auto", DESC["jHpqPOc9TCA"][0])
named = [(s["name"], s["lines"]) for s in st if s["name"]]
check("extract_language: stanzas with names (compat)", named == JH, repr(named))


# ================================================================== 2. arrange_lines on synthetic transcripts
def mk_lines(stanzas):
    """[[line, ...], ...] or [(section, [line, ...]), ...] -> clean_lyrics()-style line dicts."""
    out = []
    for k, st in enumerate(stanzas):
        sec, ls = st if isinstance(st, tuple) else (None, st)
        out += [{"line": l, "section": sec, "stanza": k} for l in ls]
    return out


def sung_stream(lines, order, filler=()):
    """ASR unit stream of the text lines `order` (indices) sung one after another; `filler` units between
    stanza occurrences (ad-libs)."""
    units = []
    for n, i in enumerate(order):
        if n and filler and (lines[i]["stanza"] != lines[order[n - 1]]["stanza"] or i <= order[n - 1]):
            units += list(filler)
        units += _units(lines[i]["line"], "zh")
    return units


def stanza_order(lines, stanzas_sung):
    """Stanza ids sung -> line indices."""
    return [i for k in stanzas_sung for i, l in enumerate(lines) if l["stanza"] == k]


def occurrences(sung):
    """[(stanza, (src, ...)), ...] per occurrence (needs label_sections' occ)."""
    res, last = [], None
    for s in sung:
        if s["occ"] != last:
            res.append((s["stanza"], []))
            last = s["occ"]
        res[-1][1].append(s["src"])
    return [(k, tuple(v)) for k, v in res]


SONG = [["聽海浪唱著", "看夕陽說著", "祢的美", "就算一個人也可以和祢約會"],          # 0 verse 1 (祢的美: 3 units)
        ["城市的喧囂", "夜景的美好", "祢陪我", "看我最愛的電影也陪我唱歌"],          # 1 verse 2
        ["祢創造各有不同", "每個行星都走在", "主的道路中間"]]                      # 2 chorus
L = mk_lines(SONG)

# ---- (a) stanzas listed once, sung A B C A B C C -> 7 occurrences, a header for each
order = stanza_order(L, [0, 1, 2, 0, 1, 2, 2])
sung, dropped = arrange_lines(L, sung_stream(L, order), "zh", log=quiet)
check("arrange (a) A B C A B C C: every line in sung order", [s["src"] for s in sung] == order,
      repr([s["src"] for s in sung]))
check("arrange (a): nothing dropped", dropped == [], repr(dropped))
label_sections(L, sung)
occ = occurrences(sung)
check("arrange (a): 7 stanza occurrences", [k for k, _ in occ] == [0, 1, 2, 0, 1, 2, 2], repr(occ))
txt = build_lyrics_txt(sung)
heads = [x for x in txt.splitlines() if x.startswith("[")]
check("arrange (a): build_lyrics_txt has a header per occurrence", len(heads) == 7, txt)
check("arrange (a): names Verse 1 / Verse 2 / Chorus",
      heads == ["[Verse 1]", "[Verse 2]", "[Chorus]", "[Verse 1]", "[Verse 2]", "[Chorus]", "[Chorus]"], repr(heads))
check("arrange (a): lyrics txt lines", [x for x in txt.splitlines() if x and not x.startswith("[")] ==
      [L[i]["line"] for i in order])
check("arrange (a): anchored lines carry increasing ASR spans", all(
    a["asr"][1] <= b["asr"][0] + 1 for a, b in zip([s for s in sung if s["asr"]], [s for s in sung if s["asr"]][1:])))
check("arrange (a): with ad-libs between stanzas, same order",
      [s["src"] for s in arrange_lines(L, sung_stream(L, order, filler=_units("哦耶 哦", "zh")), "zh",
                                       log=quiet)[0]] == order)

# ---- (b) lines never sung are dropped, never force-fitted
L_b = mk_lines(SONG + [["遠方的燈塔照亮", "黑夜裡的歸航船"]])          # stanza 3 never sung
order_b = [i for i in stanza_order(L_b, [0, 1, 2]) if i != 4]        # 城市的喧囂 not sung
sung, dropped = arrange_lines(L_b, sung_stream(L_b, order_b), "zh", log=quiet)
check("arrange (b): a stanza never sung is dropped", 11 in dropped and 12 in dropped, repr(dropped))
check("arrange (b): a line never sung is dropped", 4 in dropped, repr(dropped))
check("arrange (b): the rest in order", [s["src"] for s in sung] == order_b, repr([s["src"] for s in sung]))

# ---- (c) a short line (< 4 units) between two anchored neighbours is filled in
sung, dropped = arrange_lines(L, sung_stream(L, stanza_order(L, [0, 1, 2])), "zh", log=quiet)
by_src = {s["src"]: s for s in sung}
check("arrange (c): short lines 祢的美 / 祢陪我 filled in, in place", [s["src"] for s in sung] == list(range(len(L))),
      repr([s["src"] for s in sung]))
check("arrange (c): neighbours are anchored", all(by_src[i]["asr"] for i in (1, 3, 5, 7)))
# ... but not when the gap between the neighbours is empty (the short line was not sung)
order_c = [i for i in stanza_order(L, [0, 1, 2]) if i != 2]
sung, dropped = arrange_lines(L, sung_stream(L, order_c), "zh", log=quiet)
check("arrange (c): short line NOT sung (no room in the gap) is dropped", 2 in dropped,
      repr([s["src"] for s in sung]))


# ---- (d) ASR errors: homophones (~20% of units) and a few random characters
def homophone_table(pool):
    """unit -> [other units with a common pinyin reading] over a pool of (simplified) characters."""
    pool = sorted({u for u in pool if CJK_RE.fullmatch(u)})
    return {x: [y for y in pool if y != x and unit_similarity(x, y) > 0 and unit_similarity(x, y) < 2]
            for x in pool}


POOL = set()
for t, d in DESC.values():
    POOL.update(_units(t + d, "zh"))
POOL.update(_units("".join(l["line"] for l in L), "zh"))
POOL.update(_units("是事世市式試視示士勢逝適釋室侍飾誓仕柿識失師詩施獅濕十時實食石拾蝕始使史駛屎", "zh"))
HOMO = homophone_table(POOL)
RANDOM_CHARS = _units("龍虎鳳龜鶴鷹豹熊鹿貓狗雞鴨鵝羊牛馬豬兔", "zh")


def corrupt(units, rng, homo_rate=0.2, n_random=3):
    out = list(units)
    idx = [i for i, u in enumerate(out) if HOMO.get(u)]
    for i in rng.sample(idx, int(round(homo_rate * len(out)))):
        out[i] = rng.choice(HOMO[out[i]])
    for i in rng.sample(range(len(out)), n_random):
        out[i] = rng.choice(RANDOM_CHARS)
    return out


order = stanza_order(L, [0, 1, 2, 0, 1, 2, 2])
clean = sung_stream(L, order)
check("arrange (d): homophone table has candidates for most units",
      sum(1 for u in clean if HOMO.get(u)) >= 0.6 * len(clean))
ok_seeds = []
for seed in range(6):
    noisy = corrupt(clean, random.Random(seed))
    n_bad = sum(1 for a, b in zip(clean, noisy) if a != b)
    sung, dropped = arrange_lines(L, noisy, "zh", log=quiet)
    good = [s["src"] for s in sung] == order and not dropped
    label_sections(L, sung)
    good = good and [k for k, _ in occurrences(sung)] == [0, 1, 2, 0, 1, 2, 2]
    if good:
        ok_seeds.append(seed)
    else:
        print(f"     seed {seed}: {n_bad}/{len(clean)} units wrong -> {[s['src'] for s in sung]} dropped {dropped}")
check("arrange (d): ~20% homophones + 3 random characters -> chain still right (6 seeds)", len(ok_seeds) == 6,
      f"ok seeds {ok_seeds}")

# ---- (e) a 2-line stanza sung twice in a row (A A) -> two occurrences, not one
L_e = mk_lines([["清晨的風吹過山岡", "陽光灑在小路上", "我要向祢獻上感恩", "因祢的愛永遠不變"],
                ["我要歌頌祢的名", "直到永永遠遠"]])
order_e = stanza_order(L_e, [0, 1, 1])
sung, dropped = arrange_lines(L_e, sung_stream(L_e, order_e), "zh", log=quiet)
check("arrange (e) V R R: every line in sung order", [s["src"] for s in sung] == order_e, repr([s["src"] for s in sung]))
label_sections(L_e, sung)
check("arrange (e): R R -> two occurrences", [k for k, _ in occurrences(sung)] == [0, 1, 1], repr(occurrences(sung)))
check("arrange (e): build_lyrics_txt has 3 headers", build_lyrics_txt(sung).count("[") == 3, build_lyrics_txt(sung))
check("arrange (e): repeated stanza named Chorus", [s["section"] for s in sung if s["stanza"] == 1] == ["Chorus"] * 4)
order_e2 = stanza_order(L_e, [1, 1])                                   # only the 2-line refrain, twice
sung, dropped = arrange_lines(L_e, sung_stream(L_e, order_e2), "zh", log=quiet)
label_sections(L_e, sung)
check("arrange (e): R R alone -> two occurrences, verse dropped",
      [s["src"] for s in sung] == order_e2 and [k for k, _ in occurrences(sung)] == [1, 1] and dropped == [0, 1, 2, 3],
      repr(([s["src"] for s in sung], dropped)))

# ---- (f) identical lines inside a stanza (sEqW0BXLX9A): the chain follows the text, repeats included
L_f = mk_lines(SE)
order_f = stanza_order(L_f, [0, 1, 1])
sung, dropped = arrange_lines(L_f, sung_stream(L_f, order_f), "zh", log=quiet)
check("arrange (f) identical lines in the text: chain follows the text order", [s["src"] for s in sung] == order_f,
      repr([s["src"] for s in sung]))
label_sections(L_f, sung)
check("arrange (f): 3 occurrences", [k for k, _ in occurrences(sung)] == [0, 1, 1], repr(occurrences(sung)))

# ---- (g) the text writes every repeat out (A B C C) but the recording sings A B C: the text order is followed,
# the unused copy of C is dropped - and not reported as "not heard" (its text was sung)
SONG_G = SONG + [SONG[2]]
L_g = mk_lines(SONG_G)
order_g = stanza_order(L_g, [0, 1, 2])
sung, dropped = arrange_lines(L_g, sung_stream(L_g, order_g), "zh", log=quiet)
check("arrange (g) text A B C C, sung A B C: the text order", [s["src"] for s in sung] == order_g,
      repr([s["src"] for s in sung]))
check("arrange (g): the copy is dropped", dropped == [i for i, l in enumerate(L_g) if l["stanza"] == 3], repr(dropped))
label_sections(L_g, sung)
rep = arrangement_report(L_g, sung, dropped)
check("arrange (g): the dropped copy is not reported as not heard", not any("not heard" in m for m in rep), repr(rep))

# ---- (h) talk and ad-libs between stanzas (a worship leader) are garbage, the order is kept
talk = _units("好讓我們一起高舉雙手來敬拜祂哈利路亞", "zh")
sung, dropped = arrange_lines(L, sung_stream(L, order, filler=talk), "zh", log=quiet)
check("arrange (h): with talk between stanzas, same order", [s["src"] for s in sung] == order,
      repr([s["src"] for s in sung]))

# ---- nothing recognisable: everything dropped
sung, dropped = arrange_lines(L, _units("龍虎鳳龜鶴鷹豹熊鹿貓狗雞鴨鵝羊牛馬豬兔" * 3, "zh"), "zh", log=quiet)
check("arrange: unrelated transcript -> nothing sung, all dropped", sung == [] and dropped == list(range(len(L))),
      repr(([s["src"] for s in sung], dropped)))


# ================================================================== 3. section names
st4 = [{"name": None} for _ in range(5)]
names = name_sections(st4, [(0,), (1,), (2,), (0,), (1,), (2,), (3,), (2,), (4,)])
check("names: most repeated -> Chorus, earlier -> Verse 1/2, later new -> Bridge / Bridge 2",
      names == {0: "Verse 1", 1: "Verse 2", 2: "Chorus", 3: "Bridge", 4: "Bridge 2"}, repr(names))
names = name_sections([{"name": None} for _ in range(3)], [(0,), (1,), (2,)])
check("names: nothing repeated -> no Chorus, Verse 1/2/3", names == {0: "Verse 1", 1: "Verse 2", 2: "Verse 3"},
      repr(names))
names = name_sections([{"name": None} for _ in range(3)], [(0,), (1,), (1,)])
check("names: a stanza never sung still gets a name", names.get(2) and names[1] == "Chorus" and names[0] == "Verse 1",
      repr(names))
names = name_sections([{"name": "副歌"}, {"name": None}, {"name": None}], [(1,), (0,), (2,), (0,), (0,)])
check("names: user names kept, the repeated user Chorus not renamed",
      names[0] == "副歌" and "Chorus" not in names.values() and names[1] == "Verse 1", repr(names))

# label_sections keeps the user's headers (WlGLJIbbzZU: Verse 1 / Pre-Chorus / Chorus 1 / Bridge / Chorus 2)
L_w = mk_lines(WL)
sung = [dict(L_w[i], src=i, asr=None) for i in stanza_order(L_w, [0, 1, 2, 3, 4, 5, 6, 6])]
label_sections(L_w, sung)
heads = [x for x in build_lyrics_txt(sung).splitlines() if x.startswith("[")]
check("label_sections: user section names kept",
      heads == ["[Verse 1]", "[Verse 1]", "[Pre-Chorus]", "[Chorus 1]", "[Chorus 1]", "[Bridge]", "[Chorus 2]",
                "[Chorus 2]"], repr(heads))
# partly named: named stanzas keep their name, the unnamed repeated one becomes Chorus
L_p = mk_lines([("Intro", ["清晨的風吹過山岡"]), (None, SONG[0]), (None, SONG[2])])
sung = [dict(L_p[i], src=i, asr=None) for i in stanza_order(L_p, [0, 1, 2, 1, 2, 2])]
label_sections(L_p, sung)
heads = [x for x in build_lyrics_txt(sung).splitlines() if x.startswith("[")]
check("label_sections: partly named", heads == ["[Intro]", "[Verse 1]", "[Chorus]", "[Verse 1]", "[Chorus]", "[Chorus]"],
      repr(heads))
check("label_sections: occ numbers count occurrences", [s["occ"] for s in sung] ==
      [0] + [1] * 4 + [2] * 3 + [3] * 4 + [4] * 3 + [5] * 3, repr([s["occ"] for s in sung]))


# ================================================================== 4. asr_unit_stream
segs = [
    {"start": 10.0, "end": 12.0, "text": "聽海浪唱著",
     "words": [{"word": "聽海", "start": 10.0, "end": 10.6}, {"word": "，", "start": 10.6, "end": 10.7},
               {"word": "浪", "start": 10.7, "end": 11.0}, {"word": "唱著", "start": 11.2, "end": 12.0}]},
    {"start": 20.0, "end": 24.0, "text": "看夕陽 說著"},                             # no word times
    {"start": 30.0, "end": 31.0, "text": "Hello world",
     "words": [{"word": " Hello", "start": 30.0, "end": 30.4}, {"word": " World", "start": 30.5, "end": 30.5}]},
]
units, times = asr_unit_stream(segs, "zh")
check("asr stream: unit and time lists have equal length", len(units) == len(times), f"{len(units)} vs {len(times)}")
check("asr stream: units normalised (simplified, lower case), punctuation-only words skipped",
      units == [norm_unit(c, "zh") for c in "聽海浪唱著看夕陽說著"] + ["hello", "world"]
      and units[0] == "听" and units[7] == "阳", repr(units))
check("asr stream: word timestamps used (spread inside a multi-unit word)",
      [round(t, 3) for t in times[:5]] == [10.0, 10.3, 10.7, 11.2, 11.6], repr(times[:5]))
check("asr stream: no word times -> spread linearly inside the segment",
      [round(t, 3) for t in times[5:10]] == [20.0, 20.8, 21.6, 22.4, 23.2], repr(times[5:10]))
check("asr stream: zero-length word still advances (end >= start + 0.05)",
      times[10] == 30.0 and abs(times[11] - 30.5) < 1e-9, repr(times[10:]))
check("asr stream: times non-decreasing", all(a <= b for a, b in zip(times, times[1:])))
check("asr stream: empty input", asr_unit_stream([], "zh") == ([], []))
check("asr stream: a segment with empty word list falls back to its text",
      asr_unit_stream([{"start": 0.0, "end": 1.0, "text": "主愛", "words": []}], "zh") == (["主", "爱"], [0.0, 0.5]))


# ================================================================== 5. arrange_lyrics end to end
RAW = ("《祢的創造》Your Creation\n詞曲：某某\n\n" + "\n\n".join("\n".join(s) for s in SONG) + "\n\nhttps://example.com\n")
order = stanza_order(L, [0, 1, 2, 0, 1, 2, 2])
segs, t = [], 5.0
for n, i in enumerate(order):
    text = L[i]["line"]
    k = len(_units(text, "zh"))
    if n % 2:   # every other line with word timestamps, one word per character
        words = [{"word": ch, "start": t + 0.3 * j, "end": t + 0.3 * j + 0.25} for j, ch in enumerate(text)]
        segs.append({"start": t, "end": t + 0.3 * k, "text": text, "words": words})
    else:
        segs.append({"start": t, "end": t + 0.3 * k, "text": text})
    t += 0.3 * k + (4.0 if n + 1 < len(order) and L[order[n + 1]]["stanza"] != L[i]["stanza"] else 0.5)
logged = []
lang, sung, dropped = arrange_lyrics(RAW, segs, "auto", "祢的創造 Your Creation (Live)", log=logged.append)
check("e2e: lang zh", lang == "zh", lang)
check("e2e: sung order with repeats", [s["src"] for s in sung] == order, repr([s["src"] for s in sung]))
check("e2e: nothing dropped", dropped == [], repr(dropped))
anch = [s for s in sung if s["time"] is not None]
check("e2e: every long line (>= 6 units) is anchored with a time span",
      all(s["time"] is not None for s in sung if len(_units(s["line"], "zh")) >= 6), repr([s["time"] for s in sung]))
check("e2e: time spans monotonic along the sung order",
      all(a["time"][0] <= a["time"][1] <= b["time"][0] for a, b in zip(anch, anch[1:])),
      repr([s["time"] for s in anch]))
check("e2e: each time span lies inside its line's own segment", all(
    segs[n]["start"] - 1e-6 <= s["time"][0] <= s["time"][1] <= segs[n]["end"] + 1e-6
    for n, s in enumerate(sung) if s["time"] is not None))
E2E_HEADS = [x for x in build_lyrics_txt(sung).splitlines() if x.startswith("[")]
check("e2e: sections", E2E_HEADS ==
      ["[Verse 1]", "[Verse 2]", "[Chorus]", "[Verse 1]", "[Verse 2]", "[Chorus]", "[Chorus]"], repr(E2E_HEADS))
check("e2e: report logged (sung order)", any("sung order" in m for m in logged), repr(logged))
lang, sung, dropped = arrange_lyrics(RAW, [{"start": 0.0, "end": 5.0, "text": "龍虎鳳龜鶴鷹豹熊鹿"}], "zh",
                                     log=quiet)
check("e2e: nothing located -> given order kept, no times",
      [s["src"] for s in sung] == list(range(len(L))) and all(s["time"] is None for s in sung) and dropped == [])
try:
    arrange_lyrics("https://example.com\n詞曲：某某\n", segs, "zh", log=quiet)
    raised = False
except ValueError:
    raised = True
check("e2e: no lyric lines -> ValueError", raised)


# ================================================================== 6. worst-case pasted text
# Every section once, labels inline or with typos, in an order that is not the sung order, a whole stanza on
# one row, instructions and promo lines; the transcript has talk and subtitle junk between the stanzas.
WORST = ("詞曲：王小明 編曲：陳大文\n"
         "[Chour] 祢創造各有不同 每個行星都走在 主的道路中間\n\n"
         "Verse: 聽海浪唱著\n看夕陽說著\n祢的美\n就算一個人也可以和祢約會\n\n"
         "Verse 2：城市的喧囂 夜景的美好 祢陪我 看我最愛的電影也陪我唱歌\n\n"
         "Repeat Chorus x2\n副歌重複兩次\n(間奏)\n歡迎訂閱我們的頻道，記得按讚分享開啟小鈴鐺！\n")
_, wl = clean_lyrics(WORST, "zh")
check("worst: inline labels taken off, credits / instructions / promo dropped",
      [l["line"] for l in wl] == ["祢創造各有不同 每個行星都走在 主的道路中間", "聽海浪唱著", "看夕陽說著", "祢的美",
                                  "就算一個人也可以和祢約會", "城市的喧囂 夜景的美好 祢陪我", "看我最愛的電影也陪我唱歌"],
      repr([l["line"] for l in wl]))
check("worst: inline labels start their sections (typo kept as the user wrote it)",
      [l["section"] for l in wl] == ["Chour"] + ["Verse"] * 4 + ["Verse 2"] * 2, repr([l["section"] for l in wl]))
check("worst: a row holding a stanza is split into lines of at most 16 units, nothing lost",
      all(len(_units(l["line"], "zh")) <= 16 for l in wl[5:])
      and "".join(_units(" ".join(l["line"] for l in wl[5:]), "zh")) == "".join(_units(
          "城市的喧囂 夜景的美好 祢陪我 看我最愛的電影也陪我唱歌", "zh")))
_, sl = clean_lyrics("男：讚美祢 女：敬拜祢\n(合) 哈利路亞 哈利路亞\nChorus: 我要一次又一次\n\n"
                     "這首歌描述了大衛在曠野中的經歷，他在困境中仍然尋求神。我們盼望透過這首歌與你一起經歷神。\n", "zh")
check("worst: singer labels removed anywhere in the line; a lyric with 一次 is not an instruction; prose dropped",
      [l["line"] for l in sl] == ["讚美祢 敬拜祢", "哈利路亞 哈利路亞", "我要一次又一次"], repr([l["line"] for l in sl]))
_, cl = clean_lyrics("V1: 在乾旱無水之地 我渴慕祢\nPC: 在曠野無人之處 我尋求祢\nCh2：住在祢裡面\n", "zh")
check("worst: section codes become names (V1 -> Verse 1, PC -> Pre-Chorus, Ch2 -> Chorus 2)",
      [l["section"] for l in cl] == ["Verse 1", "Pre-Chorus", "Chorus 2"], repr(cl))
_, el = clean_lyrics("Key: G\nTempo: 72\nV1: Amazing grace how sweet the sound\nThat saved a wretch like me\n", "auto")
check("worst: English 'Key: G' / 'Tempo: 72' are not taken for label + lyric",
      [l["line"] for l in el] == ["Amazing grace how sweet the sound", "That saved a wretch like me"], repr(el))
check("worst: a long lyric line without spaces is not split",
      [l["line"] for l in clean_lyrics("[Verse] 神啊我的心切慕祢，如鹿切慕溪水；\n", "zh")[1]] == ["神啊我的心切慕祢，如鹿切慕溪水；"])
# sung: Verse, Verse 2, Chorus, talk, Verse 2, Chorus, Chorus (the text lists Chorus first)
order = stanza_order(wl, [1, 2, 0, 2, 0, 0])
segs, t = [], 3.0
for n, i in enumerate(order):
    text = wl[i]["line"]
    k = len(_units(text, "zh"))
    segs.append({"start": t, "end": t + 0.4 * k, "text": text,
                 "words": [{"word": ch, "start": t + 0.4 * j, "end": t + 0.4 * j + 0.3}
                           for j, ch in enumerate(_units(text, "zh"))]})
    t += 0.4 * k + 0.6
    if n == 6:  # the leader talks, then a subtitle hallucination
        for junk in ("我們一起來敬拜 哈利路亞 感謝主 大家一起唱", "歡迎訂閱 按讚 分享 開啟小鈴鐺"):
            segs.append({"start": t, "end": t + 3.0, "text": junk})
            t += 4.0
_, wsung, wdrop = arrange_lyrics(WORST, segs, "zh", log=quiet)
check("worst: sung order recovered (sections in their own order, repeats, talk ignored)",
      [x["src"] for x in wsung] == order, repr([x["src"] for x in wsung]))

# a slow line held over an interlude: the span counts singing only
slow = [{"line": "藏我在 翅膀蔭下 遮蓋我 在你大能手中", "section": None, "stanza": 0}]
su = _units(slow[0]["line"], "zh")
st = [0.0, 1.5, 3.0, 4.5, 6.0, 7.5, 9.0] + [15.0 + 1.5 * j for j in range(len(su) - 7)]  # 5 s interlude after 下
sung_slow, _ = arrange_lines(slow, su, "zh", log=quiet, asr_times=st,
                             vocal_spans=[(0.0, 10.0), (15.0, 15.0 + 1.5 * (len(su) - 7))])
check("slow line over an interlude still matches (span counted in singing seconds)",
      len(sung_slow) == 1 and sung_slow[0]["asr"] is not None, repr(sung_slow))
sung_glued, _ = arrange_lines(slow, su, "zh", log=quiet, asr_times=st, vocal_spans=[(0.0, 40.0)])
check("... but not over the whole line when there was singing in the gap (two passages glued)",
      not sung_glued or sung_glued[0]["asr"] != (0, len(su)), repr(sung_glued))

# a row of six 5-unit chunks: by length alone it splits into three lines of 10; the singer pauses after the
# third chunk only (two lines of 15) -> resplit_rows follows the recording
ROW = "天父的慈愛 永遠不改變 祢的信實啊 每天都新鮮 我要來歌頌 直到永永遠"
_, rl = clean_lyrics("[Verse] " + ROW + "\n", "zh")
words, t = [], 2.0
for i, u in enumerate(_units(ROW, "zh")):
    words.append({"word": u, "start": t, "end": t + 0.35})
    t += 2.5 if i + 1 == 15 else 0.4
_, rsung, _ = arrange_lyrics("[Verse] " + ROW + "\n", [{"start": 2.0, "end": t, "text": ROW, "words": words}], "zh",
                             log=quiet)
check("row: without the recording a 30-unit row splits by length (three lines of 10)",
      [len(_units(l["line"], "zh")) for l in rl] == [10, 10, 10], repr([l["line"] for l in rl]))
check("row: with the recording it splits where the singer pauses (two lines of 15)",
      [x["line"] for x in rsung] == ["天父的慈愛 永遠不改變 祢的信實啊", "每天都新鮮 我要來歌頌 直到永永遠"],
      repr([x["line"] for x in rsung]))

# two transcripts (Whisper, Qwen3-ASR): the lyrics are arranged with the one they explain best
good = [{"start": 5.0 + 4 * n, "end": 8.0 + 4 * n, "text": L[i]["line"]} for n, i in enumerate(stanza_order(L, [0, 1, 2]))]
bad = [dict(g, text="請不吝點讚訂閱轉發打賞支持明鏡與點點欄目" if n % 2 else g["text"]) for n, g in enumerate(good)]
logged = []
_, s2, _ = arrange_lyrics(RAW, bad, "zh", log=logged.append, alt_segments=good)
check("two transcripts: the one the lyrics explain best is used (every line found)",
      [x["src"] for x in s2] == stanza_order(L, [0, 1, 2]) and all(x["time"] for x in s2), repr([x["src"] for x in s2]))
check("two transcripts: the choice is logged", any("transcript used: Qwen3-ASR" in m for m in logged), repr(logged[:3]))
logged = []
_, s3, _ = arrange_lyrics(RAW, good, "zh", log=logged.append, alt_segments=bad)
check("two transcripts: Whisper kept when it is the better one",
      any("transcript used: Whisper" in m for m in logged) and [x["src"] for x in s3] == stanza_order(L, [0, 1, 2]),
      repr(logged[:3]))

# re-timing: lines both transcripts heard take Whisper's times; a line only the second one heard keeps its time
# when it fits between its re-timed neighbours, else it is placed between them
def occ(line, t):
    return {"line": line, "time": t, "window": t, "anchors": [(0, t[0], t[0] + 0.3)] if t else None}


q = [occ("住在祢裡面", (120.0, 124.0)), occ("如同枝子", (125.0, 128.0)), occ("住在祢裡面", (131.0, 134.0)),
     occ("領受生命", (136.0, 139.0)), occ("只有我聽到", (200.0, 203.0))]
w = [occ("住在祢裡面", (115.0, 119.0)), occ("如同枝子", (122.0, 125.0)), occ("住在祢裡面", (129.0, 132.0)),
     occ("領受生命", (135.0, 138.0)), occ("尾聲", (150.0, 152.0))]
k = _retime(q, w)
check("retime: lines heard by both take Whisper's times (a repeated line on the neighbouring repeat is fixed)",
      k == 4 and [x["time"][0] for x in q[:4]] == [115.0, 122.0, 129.0, 135.0] and q[0]["anchors"][0][1] == 115.0,
      repr([x["time"] for x in q]))
check("retime: a line only the second transcript heard keeps its time when it fits", q[4]["time"] == (200.0, 203.0))
q = [occ("住在祢裡面", (120.0, 124.0)), occ("只有我聽到", (126.0, 127.0)), occ("如同枝子", (125.0, 128.0))]
w = [occ("住在祢裡面", (115.0, 119.0)), occ("如同枝子", (122.0, 125.0))]
_retime(q, w)
check("retime: ... and is placed between its neighbours when it does not",
      q[1]["time"] is None and q[1]["window"] is None and q[1]["anchors"] is None, repr(q[1]))

print()
print("ALL PASS" if not fails else f"{len(fails)} FAIL: " + ", ".join(fails))
sys.exit(1 if fails else 0)
