"""Conservative lexical guard for explicit intent contradictions.

This guard blocks high-confidence action/direction conflicts before semantic reuse.
It is not a general natural-language contradiction detector; uncertain pairs still
need domain labels and an optional learned validator.
"""
from __future__ import annotations
import re

_FAMILIES={
 'enable_disable':(
  r'\b(?:enable|enabled|enabling|turn\s+on|switch\s+on|activate|allow|permit|let|unblock|start|resume|grant|grants|granting)\b',
  r'\b(?:disable|disabled|disabling|turn\s+off|switch\s+off|deactivate|block|prevent|stop|pause|revoke|revokes|revoking)\b'),
 'increase_decrease':(
  r'\b(?:increase|increases|increased|increasing|raise|raises|raised|raising|boost|grow|higher|larger|bigger|more|up)\b',
  r'\b(?:decrease|decreases|decreased|decreasing|reduce|reduces|reduced|reducing|lower|lowers|lowered|lowering|diminish|smaller|less|down|shrink)\b'),
 'add_remove':(
  r'\b(?:deposit|add(?:\s+(?:money|cash|funds))?\s+(?:to|into)|put\s+(?:(?:\$?\d+(?:\.\d{1,2})?|money|cash|funds)(?:\s+dollars?)?\s+)?(?:into|in|to)|pay\s+into|top\s+up|transfer(?:\s+(?:money|cash|funds))?\s+(?:into|to)|move\s+(?:money|cash|funds)\s+(?:into|to))\b',
  r'\b(?:withdraw|take\s+(?:(?:\$?\d+(?:\.\d{1,2})?|money|cash|funds)(?:\s+dollars?)?\s+)?(?:back\s+)?out|remove|transfer(?:\s+(?:money|cash|funds))?\s+(?:out|from)|move\s+(?:money|cash|funds)\s+(?:out|from))\b'),
 'cancel_confirm':(r'\b(?:cancel|terminate)\b',r'\b(?:confirm|keep|reinstate)\b'),
 'encrypt_decrypt':(r'\bencrypt\b',r'\bdecrypt\b'),
 'upload_download':(r'\b(?:upload|import|push)\b',r'\b(?:download|export|pull)\b'),
 'ascending_descending':(r'\b(?:ascending|smallest\s+to\s+largest|lowest\s+to\s+highest)\b',r'\b(?:descending|largest\s+to\s+smallest|highest\s+to\s+lowest)\b'),
 'zoom_direction':(r'\b(?:zoom\s+in|closer|magnify)\b',r'\b(?:zoom\s+out|farther|reduce\s+scale)\b')
}
_NEGATION=re.compile(r"\b(?:not|never|don't|do\s+not|cannot|can't)\s+$",re.I)
_ROUTE=re.compile(r'\bfrom\s+(.+?)\s+(?:to|into|onto)\s+(.+?)(?=[,.;!?]|$)',re.I)
_FINANCIAL=re.compile(r'\b(?:account|bank|card|cash|money|funds?|balance|savings|checking|loan|brokerage|deposit|withdraw|dollars?|\$|€|£)\b',re.I)


def _signature(text:str):
    lower=' '.join(text.casefold().split()); result={}
    for name,(positive,negative) in _FAMILIES.items():
        found=set()
        for side,pattern in ((1,positive),(-1,negative)):
            for match in re.finditer(pattern,lower):
                before=lower[max(0,match.start()-18):match.start()]
                polarity=-side if _NEGATION.search(before) else side
                found.add(polarity)
        if found: result[name]=found
    # Generic add/remove language is only considered a financial flow when
    # both texts mention a money/account context.
    if not _FINANCIAL.search(lower): result.pop('add_remove',None)
    # Granting and removing permissions are opposite only in an access-control
    # context; avoid interpreting ordinary "give/remove" language as polarity.
    if re.search(r'\b(?:access|permission|privilege|authorization|rights?)\b',lower):
        side=set()
        if re.search(r'\b(?:give|grant|provide|allow)\b',lower): side.add(1)
        if re.search(r'\b(?:remove|revoke|deny|take\s+away)\b',lower): side.add(-1)
        if side: result['access_permission']=side
    return result


def _route(text:str):
    lower=' '.join(text.casefold().split()); match=_ROUTE.search(lower)
    if not match:return None
    return tuple(re.sub(r'\s+',' ',part.strip(' \t\n\r.,!?;:')).casefold() for part in match.groups())


def detect_intent_conflict(query:str,candidate:str)->str|None:
    """Return a reason for clear opposite intent or reversed route, else None."""
    left=_signature(query); right=_signature(candidate)
    for family in left.keys() & right.keys():
        # Both sides contain the same action family but request opposite polarity.
        if left[family].isdisjoint(right[family]): return f'opposite_{family}'
    a=_route(query); b=_route(candidate)
    if a and b and a!=b:
        if a==(b[1],b[0]): return 'reversed_source_destination'
        return 'different_source_destination'
    return None
