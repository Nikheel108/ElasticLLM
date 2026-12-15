"""Summaries derived only from stored request routing records."""

def model_distribution(rows):
    counts={}
    for row in rows:
        name=row.get("selected_model") or "No model selected"
        counts[name]=counts.get(name,0)+1
    total=len(rows)
    return [{"model":name,"requests":count,"percent":(100*count/total if total else 0)} for name,count in sorted(counts.items())]


def model_switch_count(rows):
    selected=[row.get("selected_model") for row in rows if row.get("selected_model")]
    return sum(previous!=current for previous,current in zip(selected,selected[1:]))


def display_routing_reason(reason):
    return reason if reason else "Not recorded"


def ollama_processor_placement(size_bytes, vram_bytes):
    size=int(size_bytes or 0); vram=int(vram_bytes or 0)
    if size<=0: return "unknown"
    if vram<=0: return "CPU"
    if vram>=size: return "GPU"
    return "mixed"
