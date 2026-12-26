"""One isolated SDK invocation; no remote client, no persistence."""
import json
import sys
from pathlib import Path


def deny_native_network():
    """Linux syscall sandbox for the parser child, including native libraries."""
    import ctypes
    import errno
    lib=ctypes.CDLL('libseccomp.so.2')
    lib.seccomp_init.argtypes=[ctypes.c_uint32];lib.seccomp_init.restype=ctypes.c_void_p
    lib.seccomp_syscall_resolve_name.argtypes=[ctypes.c_char_p];lib.seccomp_syscall_resolve_name.restype=ctypes.c_int
    lib.seccomp_rule_add.argtypes=[ctypes.c_void_p,ctypes.c_uint32,ctypes.c_int,ctypes.c_uint]
    lib.seccomp_load.argtypes=[ctypes.c_void_p];lib.seccomp_release.argtypes=[ctypes.c_void_p]
    ctx=lib.seccomp_init(0x7fff0000)  # SCMP_ACT_ALLOW
    if not ctx:raise RuntimeError('seccomp unavailable')
    try:
        for name in (b'socket',b'connect',b'socketcall',b'io_uring_setup',b'sendto',b'sendmsg',b'sendmmsg'):
            number=lib.seccomp_syscall_resolve_name(name)
            if number>=0 and lib.seccomp_rule_add(ctx,0x00050000|errno.EPERM,number,0)!=0:raise RuntimeError('seccomp rule failed')
        if lib.seccomp_load(ctx)!=0:raise RuntimeError('seccomp unavailable')
    finally:lib.seccomp_release(ctx)


def main():
    # No network or credentials in this child. Models must be preinstalled.
    import resource
    resource.setrlimit(resource.RLIMIT_CPU,(85,90))
    resource.setrlimit(resource.RLIMIT_FSIZE,(64*1024*1024,64*1024*1024))
    def deny_network(event,args):
        if event in ('socket.connect','socket.getaddrinfo','socket.gethostbyname','socket.gethostbyname_ex'):raise PermissionError('offline document processing')
    deny_native_network()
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
