"""One isolated SDK invocation; no remote client, no persistence."""
import json
import sys
from pathlib import Path


def main():
    # No network or credentials in this child. Models must be preinstalled.
    import resource
    resource.setrlimit(resource.RLIMIT_CPU,(85,90))
    resource.setrlimit(resource.RLIMIT_FSIZE,(64*1024*1024,64*1024*1024))
    def deny_network(event,args):
        if event in ('socket.connect','socket.getaddrinfo','socket.gethostbyname','socket.gethostbyname_ex'):raise PermissionError('offline document processing')
    sys.addaudithook(deny_network)
    source, target, tier, *mime = sys.argv[1:]
    if mime:
        from mineru_worker import validate
        try:validate(Path(source).read_bytes(),mime[0])
        except Exception:sys.exit(2)
    from mineru.parser import parse
    if tier not in ('basic','flash'): raise ValueError('tier')
    result=parse(source,tier=tier)
    markdown=result.markdown(add_markers=True)
    structured=result.structured_content()
    # Large visual payloads are omitted, never silently return a cut-off JSON.
    if len(json.dumps(structured,ensure_ascii=False).encode())>1_000_000: structured=None
    if len(markdown)>180_000: raise ValueError('result too large')
    Path(target).write_text(json.dumps({'markdown':markdown,'structured':structured},ensure_ascii=False),encoding='utf-8')

if __name__=='__main__':main()
