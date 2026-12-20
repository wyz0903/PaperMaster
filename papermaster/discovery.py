"""Find transferable ideas through shared constraints and local co-occurrence."""
from collections import Counter, defaultdict
from math import log
import json
import re

from .library import analysis_text, matching_snippet, normalize, tokens


# The first term names a research question, not a claim of equivalence.
FAMILIES = (
    "时延补偿|通信延迟|网络时延|反馈延迟|延迟反馈|时滞|time delay|latency|delayed feedback|delay compensation|smith predictor|communication delay",
    "部分可观测|观测缺失|传感器缺失|传感器失效|传感器故障|状态估计|遮挡|partial observability|partially observable|occlusion|missing observations|sensor dropout|state estimation|kalman filter",
    "跨域迁移|域偏移|分布偏移|域适应|仿真到现实|迁移学习|域随机化|sim to real|sim2real|domain shift|distribution shift|domain adaptation|domain randomization|transfer learning",
    "不确定性|置信区间|风险敏感|校准误差|贝叶斯推断|uncertainty|risk sensitive|confidence interval|bayesian inference|calibration error",
    "安全约束|约束满足|避障|碰撞规避|安全边界|控制屏障函数|可达性分析|safety constraints|collision avoidance|control barrier function|reachability analysis|safe exploration|chance constraints",
    "稳定性分析|无源性|能量耗散|李雅普诺夫|储能函数|稳定性证明|passivity|lyapunov|dissipativity|stability analysis|energy dissipation|storage function",
    "接触交互|接触力|阻抗控制|导纳控制|柔顺控制|触觉反馈|contact force|force feedback|impedance control|admittance control|haptic feedback|compliant control",
    "多主体协同|多智能体|多机器人|群体协作|分布式协同|一致性控制|编队控制|multi agent|multi robot|swarm intelligence|distributed coordination|consensus protocol|formation control",
    "长期依赖|长时程|长程依赖|延迟奖励|信用分配|稀疏奖励|long horizon|temporal credit assignment|delayed reward|sparse reward|long range dependence",
    "低数据量|小样本|少样本|数据稀缺|样本效率|主动学习|few shot|low resource|data scarcity|sample efficiency|active learning|limited data",
    "在线适应|非平稳|持续学习|灾难性遗忘|概念漂移|online adaptation|non stationary|continual learning|catastrophic forgetting|concept drift",
    "资源约束|带宽受限|通信开销|能耗约束|资源分配|事件触发|limited bandwidth|communication cost|resource allocation|energy budget|event triggered|resource constrained",
    "多目标权衡|帕累托|多目标优化|目标冲突|pareto|multi objective|competing objectives|trade off",
    "多尺度建模|层次结构|分层控制|多时间尺度|multiscale|multi scale|hierarchical control|time scales|coarse graining",
    "稀疏重建|压缩感知|逆问题|稀疏表示|compressed sensing|inverse problem|sparse recovery|sparse reconstruction",
    "噪声抑制|噪声鲁棒性|信号去噪|异常值剔除|抗干扰|noise suppression|denoising|noise rejection|outlier rejection|robust filtering",
    "漂移校正|累计误差|累积误差|零偏估计|漂移补偿|drift correction|bias estimation|drift compensation|error accumulation",
    "异步融合|多传感器融合|时间对齐|异步采样|多速率采样|asynchronous fusion|sensor fusion|temporal alignment|multirate sampling|asynchronous sampling",
    "故障恢复|容错控制|故障检测|冗余设计|故障隔离|fault tolerance|fault tolerant|fault isolation|fault detection|failure recovery",
    "最优传输|分布对齐|分布匹配|optimal transport|distribution matching|wasserstein distance|distribution alignment",
    "逆向设计|参数辨识|系统辨识|反演设计|inverse design|parameter identification|system identification|parameter estimation",
    "因果识别|混杂因素|反事实|因果推断|causal inference|causal identification|counterfactual|confounding",
)
STOP = set("""the and for with from using used can this that which our these their are was into
study paper based research proposed method methods approach data model models task results
performance problem new how system systems analysis learning different use also between
have has such were other more than show experimental experiments efficient via both only
under not doi author authors introduction university institute department school email
first second proposed propose present section approach work arxiv ieee proceedings journal conference abstract introduction
我们 如何 可以 有效 相关 工作 验证 不同 但是 需要 研究 分析 方法 提出 基于 问题 进行 一种 系统 通过 实验 结果 实现 模型 学习 以及 可以 本文 其中 采用""".split())


def features(text):
    return {w for w in tokens(text).split() if w not in STOP and
            (len(w) >= 3 or (len(w) == 2 and not w.isascii())) and not w.isdecimal()}


def discover(library, db, query, seed, limit, condition, params):
    groups = [s.split("|") for s in FAMILIES]
    row = db.execute("SELECT value FROM settings WHERE key='term_groups'").fetchone()
    if row:
        groups.extend(g for g in json.loads(row[0]) if g)
    aliases = {}
    for group in groups:
        for phrase in group:
            key = re.sub(r"[\s‐‑–-]+", " ", normalize(phrase)).strip()
            if key:
                aliases.setdefault(key, group[0])
    english, chinese = {}, []
    for alias in aliases:
        if alias.isascii():
            english.setdefault(alias.split()[0], []).append(alias)
        else:
            chinese.append(alias)
    chinese.sort(key=len, reverse=True)
    pattern = re.compile("|".join(map(re.escape, chinese)))
    for values in english.values():
        values.sort(key=len, reverse=True)

    def concepts(text):
        text = re.sub(r"[\s‐‑–-]+", " ", normalize(text))
        found = {}
        if not text.isascii():
            found.update(("@" + aliases[m[0]], m[0]) for m in pattern.finditer(text))
        for m in re.finditer("[a-z0-9]+", text):
            for alias in english.get(m[0], ()):
                tail = m.start() + len(alias)
                if text.startswith(alias, m.start()) and (tail == len(text) or
                        not (text[tail].isascii() and text[tail].isalnum())):
                    found["@" + aliases[alias]] = alias
                    break
        return found

    # One candidate per active document. Author names, file paths and affiliations
    # are deliberately absent from the similarity calculation.
    version = (db.total_changes, db.execute("PRAGMA data_version").fetchone()[0])
    cached = getattr(library, "_discovery", None)
    if cached and cached[0] == version:
        _, documents, frequency = cached
    else:
        library._discovery = None
        documents = {}
        pool = {}
        frequency = Counter()
        for identifier, title, abstract in db.execute(
                "SELECT d.id,d.title,d.abstract FROM documents d WHERE d.status='active' ORDER BY d.id"):
            sources = [("metadata", None, title + "\n" + abstract[:5000])]
            sources.extend(("analysis", i, analysis_text(json.loads(content))[:4000])
                           for i, content in db.execute(
                "SELECT id,content FROM analyses WHERE document_id=? ORDER BY id DESC LIMIT 3", (identifier,)))
            sources.extend(("fulltext", n, text) for n, text in db.execute(
                "SELECT number,substr(text,1,3500) FROM pages WHERE document_id=? AND number<=2 ORDER BY number",
                (identifier,)))
            profile = {}
            for kind, index, text in sources:
                if not text:
                    continue
                names = concepts(text)
                weight = {"metadata": 1, "analysis": .85, "fulltext": .6}[kind]
                for term in features(text) | names.keys():
                    term = pool.setdefault(term, term)
                    profile.setdefault(term, (names.get(term, term), kind, index, weight))
            for term in features(title) | concepts(title).keys():
                if term in profile:
                    profile[term] = (*profile[term][:3], 1.6)
            documents[identifier] = profile
            frequency.update(profile.keys())
        if library._session is db:
            library._discovery = (version, documents, frequency)
    if seed and seed not in documents:
        raise ValueError(f"Unknown document: {seed}")
    eligible = {r[0] for r in db.execute("SELECT d.id FROM documents d WHERE " + condition, params)}
    size = len(documents)

    def value(term):
        return (2.8 if term.startswith("@") else 1) * log(1 + size / (1 + frequency[term]))

    def best(terms, count):
        return sorted(terms, key=lambda t: (-value(t), t))[:count]

    roots = features(query) | concepts(query).keys()
    if seed:
        profile = documents[seed]
        # Unique terms such as names or sample identifiers cannot lead to another paper.
        shared = (t for t in profile if frequency[t] > 1)
        roots.update(sorted(shared, key=lambda t: (-value(t) * profile[t][3], t))[:24])
    if not roots:
        return []
    direct = {}
    for identifier, profile in documents.items():
        shared = roots & profile.keys()
        if shared and identifier != seed:
            direct[identifier] = sum(value(t) * profile[t][3] for t in sorted(shared))
    # Extend through specific terms in strong matches. Require independent
    # support or a prominent term on both ends, never general background words.
    links = defaultdict(list)
    # Sample across the strongest matching mechanisms before taking more
    # intermediates from a single cluster.
    groups = defaultdict(list)
    for identifier in sorted(direct, key=direct.get, reverse=True):
        term = best(roots & documents[identifier].keys(), 1)[0]
        groups[term].append(identifier)
    intermediates = [ids[0] for ids in groups.values()]
    intermediates.extend(i for ids in groups.values() for i in ids[1:])
    for via in intermediates[:6]:
        profile = documents[via]
        candidates = (t for t in profile.keys() - roots if 2 <= frequency[t] <= max(3, size * .20)
                      and (profile[t][3] >= .85 or t.startswith("@")))
        for term in best(candidates, 18):
            links[term].append(via)
    ranked = []
    for identifier in sorted(eligible - {seed}):
        profile = documents[identifier]
        shared = roots & profile.keys()
        via = None
        if shared:
            basis = sorted(shared, key=lambda t: (not t.startswith("@"), -value(t) * profile[t][3], t))[:4]
            score = direct[identifier]
        else:
            related = [t for t in profile.keys() & links.keys() if t.startswith("@") or
                       len(links[t]) >= 2 or (profile[t][3] > 1 and documents[links[t][0]][t][3] > 1)]
            if not related:
                continue
            basis = best(related, 3)
            via = links[basis[0]][0]
            basis = [t for t in basis if via in links[t]]
            score = .42 * sum(value(t) * profile[t][3] for t in basis)
        ranked.append((identifier, score, basis, via))

    # Interleave distinct leads so a dense cluster cannot crowd out analogies.
    ranked.sort(key=lambda r: -r[1])
    seen = Counter()
    adjusted = []
    for item in ranked:
        key = (bool(item[3]), item[2][0])
        adjusted.append((item[1] / (1 + .6 * seen[key]), item))
        seen[key] += 1
    # Reserve every fifth slot for a bridge when available. A user can then
    # inspect indirect matches even in libraries with many literal hits.
    ordered = [row for _, row in sorted(adjusted, key=lambda r: -r[0])]
    reserved = [item for item in ordered if item[3]][:limit // 5]
    keep = {r[0] for r in reserved}
    selected = [r for r in ordered if r[0] not in keep][:limit - len(keep)]
    for i, item in enumerate(reserved, 1):
        selected.insert(i * 5 - 1, item)
    titles = library._records(db, sorted({r[3] for r in selected if r[3]}), ("id", "title"))
    records = library._records(db, [r[0] for r in selected], ("id", "title", "authors", "venue", "year", "abstract"))
    results = []
    for identifier, _, basis, via in selected:
        record = records[identifier]
        profile = documents[identifier]
        term, kind, index, _ = profile[basis[0]]
        text = record["title"] + "\n" + record.pop("abstract")
        if kind == "fulltext":
            text = db.execute("SELECT text FROM pages WHERE document_id=? AND number=?", (identifier, index)).fetchone()[0]
            record.update(page=index, evidence_id=f"{identifier}:page:{index}")
        if kind == "analysis":
            content, author = db.execute("SELECT content,author FROM analyses WHERE id=?", (index,)).fetchone()
            text = analysis_text(json.loads(content))
            record.update(analysis_id=index, analysis_author=author)
        record.update(match_source=kind, snippet=matching_snippet(text, [term]),
                      terms=[profile[t][0] for t in basis], concepts=[t[1:] for t in basis if t.startswith("@")])
        if via:
            origin = best(roots & documents[via].keys(), 1)[0]
            record["via"] = {"id": via, "title": titles[via]["title"], "from": documents[via][origin][0], "to": documents[via][basis[0]][0]}
        results.append(record)
    return results
