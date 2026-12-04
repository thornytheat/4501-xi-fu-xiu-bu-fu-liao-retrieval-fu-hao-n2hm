import re
from dataclasses import asdict

from ..textscan import is_ideograph, map_text, normalize
from .contracts import Gloss


def applicable(gloss, region, intent, at):
    return ((not gloss.catchment or gloss.catchment == region)
            and (not gloss.intent or gloss.intent == intent)
            and gloss.starts <= at < gloss.ends)


def literals(source):
    return [match.span(1) for match in re.finditer(r'"([^"]+)"|“([^”]+)”', source) if match.group(1)] + [
        match.span(1) for match in re.finditer(r'“([^”]+)”', source)]


def eligible_match(text, left, right, phrase):
    is_script_phrase = all(is_ideograph(letter) for letter in phrase if letter != ' ')
    if is_script_phrase:
        return True
    return ((left == 0 or not text[left - 1].isalnum() or is_ideograph(text[left - 1]))
            and (right == len(text) or not text[right].isalnum() or is_ideograph(text[right])))


def occurrences(source, rules, *, preserve_literal):
    folded, spans = map_text(source)
    protected = literals(source) if preserve_literal else ()
    proposals = []
    for gloss in rules:
        offset = 0
        while (left := folded.find(gloss.trigger, offset)) >= 0:
            right = left + len(gloss.trigger)
            offset = left + 1
            start, end = spans[left][0], spans[right - 1][1]
            if any(low < end and start < high for low, high in protected):
                continue
            if eligible_match(folded, left, right, gloss.trigger):
                proposals.append((start, end, gloss))
    return proposals


def choose(proposals):
    return sorted(proposals, key=lambda part: (part[0], -part[2].priority, -bool(part[2].catchment),
                                               -bool(part[2].intent), part[0] - part[1], part[2].key))


def rewrite(source, entries, region, intent, at, *, preserve_literal=False):
    relevant = (Gloss(**row) for row in entries.values())
    active = [rule for rule in relevant if applicable(rule, region, intent, at)]
    candidates = choose(occurrences(source, active, preserve_literal=preserve_literal))
    cursor, chunks, matches = 0, [], []
    for start, end, rule in candidates:
        if start < cursor:
            continue
        original = source[start:end]
        chunks.extend((source[cursor:start], ' '))
        if rule.mode == 'expand':
            chunks.extend((original, ' '))
        chunks.extend((rule.replacement, ' '))
        matches.append({'rule': rule.key, 'span': [start, end], 'original': original,
                        'replacement': rule.replacement, 'mode': rule.mode})
        cursor = end
    chunks.append(source[cursor:])
    return normalize(''.join(chunks)), tuple(matches)


def encode_gloss(key, row, previous):
    return asdict(Gloss.decode(key, row, previous))


def reject_cycles(entries):
    regions = {row['catchment'] for row in entries.values()} | {''}
    intents = {row['intent'] for row in entries.values()} | {''}
    bound = {row['starts'] for row in entries.values()}
    for timestamp in bound:
        for borough in regions:
            for intent in intents:
                graph = {}
                for data in entries.values():
                    entry = Gloss(**data)
                    if entry.mode == 'replace' and applicable(entry, borough, intent, timestamp):
                        graph.setdefault(entry.trigger, set()).add(entry.replacement)
                active = set()
                explored = set()

                def visit(phrase):
                    if phrase in active:
                        return True
                    if phrase in explored:
                        return False
                    active.add(phrase)
                    cyclic = any(visit(child) for child in graph.get(phrase, ()))
                    active.remove(phrase)
                    explored.add(phrase)
                    return cyclic

                if any(visit(term) for term in graph):
                    return True
    return False
