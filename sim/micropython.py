"""CPython stand-in for the `micropython` module: const() and the code emitters are no-ops."""
import builtins

# Viper annotations such as `a: ptr8` are evaluated by CPython when the function is
# defined, so the type names must exist (MicroPython knows them inside @viper only).
for _name in ("ptr", "ptr8", "ptr16", "ptr32", "uint"):
    if not hasattr(builtins, _name):
        setattr(builtins, _name, object)


def const(x):
    return x


def native(f):
    return f


def viper(f):
    return f


def mem_info(*_):
    pass


def opt_level(*_):
    return 0
