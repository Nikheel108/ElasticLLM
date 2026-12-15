"""Small dependency-free metrics for labeled model evaluation tasks."""
from __future__ import annotations

import ast
import re


def _tokens(text: str) -> list[str]:
    return re.findall(r"\w+", text.lower())


def token_f1(prediction: str, reference: str) -> float:
    pred, ref = _tokens(prediction), _tokens(reference)
    if not pred or not ref: return float(pred == ref)
    common=sum((__import__("collections").Counter(pred) & __import__("collections").Counter(ref)).values())
    if not common: return 0.0
    precision=common/len(pred); recall=common/len(ref)
    return 2*precision*recall/(precision+recall)


def rouge_l(prediction: str, reference: str) -> float:
    pred, ref = _tokens(prediction), _tokens(reference)
    if not pred or not ref: return float(pred == ref)
    previous=[0]*(len(ref)+1)
    for token in pred:
        current=[0]
        for j, target in enumerate(ref,1): current.append(previous[j-1]+1 if token==target else max(previous[j],current[-1]))
        previous=current
    lcs=previous[-1]; precision=lcs/len(pred); recall=lcs/len(ref)
    return 2*precision*recall/(precision+recall) if lcs else 0.0


def code_correctness(prediction: str) -> float | None:
    """Static correctness for the benchmark's pure add(a,b) contract; never executes model code."""
    prediction=re.sub(r"^```(?:python)?\s*|\s*```$","",prediction.strip(),flags=re.IGNORECASE)
    try: tree=ast.parse(prediction)
    except SyntaxError: return 0.0
    for node in ast.walk(tree):
        if isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef)) and node.name=="add" and len(node.args.args)>=2:
            for child in ast.walk(node):
                if isinstance(child,ast.Return) and isinstance(child.value,ast.BinOp) and isinstance(child.value.op,ast.Add):
                    left,right=child.value.left,child.value.right
                    if isinstance(left,ast.Name) and isinstance(right,ast.Name) and {left.id,right.id}=={node.args.args[0].arg,node.args.args[1].arg}:
                        return 1.0
    return 0.0


def evaluate(task_type: str, prediction: str, reference: str) -> tuple[str,float] | None:
    if task_type=="exact_match": return "exact_match",float(" ".join(prediction.strip().split()).casefold()==" ".join(reference.strip().split()).casefold())
    if task_type=="token_f1": return "token_f1",token_f1(prediction,reference)
    if task_type=="summarization": return "rouge_l",rouge_l(prediction,reference)
    if task_type=="code":
        score=code_correctness(prediction)
        return ("code_correctness",score) if score is not None else None
    return None
