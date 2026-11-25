"""Static source evidence for SQLite connection settings and schema keys."""

import ast
import re

from .extract import words
from .pairing import bindings, dotted


_REQUEST = re.compile(
    r"\s*(?:(?:show|locate|find)\s+)?(?:where|how)\s+(?:does\s+)?(?:the\s+)?"
    r"(?P<owner>[\w -]+?)\s+enabl(?:e[sd]?|ing)\s+sqlite(?:3)?\s+(?P<setting>[\w -]+?)\s+"
    r"and\s+(?:declares?|defines?)\s+(?:the\s+)?(?P<keys>[\w ,-]+?)\s+"
    r"(?:unique|uniqueness)\s+(?:constraints?|keys?)[.?]?\s*",
    re.I,
)
_SETTING = re.compile(r"\s*PRAGMA\s+(?P<key>\w+)\s*=\s*(?:ON|TRUE|1)\s*;?\s*", re.I)
_SQL_TOKEN = re.compile(r"--[^\r\n]*|/\*[\s\S]*?\*/|'(?:''|[^'])*'|\"(?:\"\"|[^\"])*\"|\w+|[^\s]")
_KEY = re.compile(r"(?:UNIQUE|PRIMARY\s+KEY)\s*\(\s*(?P<columns>\w+(?:\s*,\s*\w+)*)\s*\)", re.I)


def sqlite_policy_request(question):
    match = _REQUEST.fullmatch(question)
    if not match:
        return None
    owner = set(words(match['owner']))
    setting = '_'.join(words(match['setting']))
    keys = tuple(tuple(words(part)) for part in re.split(r'\s*(?:,\s*(?:and\s+)?|\band\b)\s*', match['keys'], flags=re.I))
    if 1 <= len(owner) <= 4 and setting and 1 <= len(keys) <= 4 and all(1 <= len(key) <= 4 for key in keys):
        return owner, setting, keys
    return None


def top_level_sql_parts(tokens, separator):
    """Split tokens at commas or semicolons outside parenthesized expressions."""
    start = depth = 0
    for i, token in enumerate(tokens):
        if token == separator and depth == 0:
            yield tokens[start:i]
            start = i + 1
        depth += (token == '(') - (token == ')')
    if depth == 0:
        yield tokens[start:]


def schema_keys(sql):
    """Extract table-level keys with simple identifiers from literal DDL."""
    tokens = [t for t in _SQL_TOKEN.findall(sql) if not t.startswith(('--', '/*'))]
    if any(token in {"'", '"', '`', '[', ']', '\x00'} for token in tokens):
        return
    for statement in top_level_sql_parts(tokens, ';'):
        if [word.upper() for word in statement[:2]] != ['CREATE', 'TABLE']:
            continue
        table_at = 5 if [word.upper() for word in statement[2:5]] == ['IF', 'NOT', 'EXISTS'] else 2
        if len(statement) <= table_at + 3 or statement[table_at + 1] != '(' or statement[-1] != ')':
            continue
        table = statement[table_at]
        if not table.isidentifier():
            continue
        for declaration in top_level_sql_parts(statement[table_at + 2:-1], ','):
            if match := _KEY.fullmatch(' '.join(declaration)):
                yield table, tuple(column.strip() for column in match['columns'].split(','))


def has_schema_keys(sql, requirements):
    available = list(dict.fromkeys(schema_keys(sql)))
    witnesses = set()
    for requirement in requirements:
        matches = []
        for table, columns in available:
            fields = {word for column in columns for word in words(column)}
            if requirement[-1] in fields and set(requirement) <= fields | set(words(table)):
                matches.append((table, columns))
        if len(matches) != 1:
            return False
        witnesses.add(matches[0])
    return len(witnesses) == len(requirements)


def expression_call(statement):
    return statement.value if isinstance(statement, ast.Expr) and isinstance(statement.value, ast.Call) else None


def literal_method(call, receiver, methods):
    if (call is not None and isinstance(call.func, ast.Attribute) and dotted(call.func.value) == receiver
            and call.func.attr in methods and len(call.args) == 1 and not call.keywords
            and isinstance(value := call.args[0], ast.Constant) and type(value.value) is str):
        return value.value
    return None


def enables_connection_setting(provider, source, setting):
    if not isinstance(provider.body[-1], ast.Return) or not isinstance(provider.body[-1].value, ast.Name):
        return False
    connection = provider.body[-1].value.id
    imports, _, _ = bindings(source.tree, source.path)
    _, stable, locals_ = bindings(provider, source.path)
    if connection not in stable:
        return False
    connected = enabled = False
    for statement in provider.body[:-1]:
        if not isinstance(statement, (ast.Assign, ast.AnnAssign, ast.Expr)):
            return False
        if (isinstance(statement, ast.Assign) and len(statement.targets) == 1
                and dotted(statement.targets[0]) == connection and isinstance(statement.value, ast.Call)):
            root, dot, member = dotted(statement.value.func).partition('.')
            connected = root not in locals_ and imports.get(root, '') + dot + member == 'sqlite3.connect'
            continue
        call = expression_call(statement)
        sql = literal_method(call, connection, {'execute'})
        if sql is not None:
            flag = _SETTING.fullmatch(sql)
            if enabled or not connected or flag is None or flag['key'].lower() != setting:
                return False
            enabled = True
            continue
        if (isinstance(statement, ast.Assign) and len(statement.targets) == 1
                and dotted(statement.targets[0]) == f'{connection}.row_factory'):
            continue
        if any(isinstance(node, ast.Name) and node.id == connection for node in ast.walk(statement)):
            return False
    return enabled


def bound_sql_policy(source, owner, setting, constraints):
    """Follow a direct constructor call to a schema writer and its provider."""
    _, stable, _ = bindings(source.tree, source.path)
    definitions = {node.name: node for node in source.tree.body if isinstance(node, ast.FunctionDef)
                   and node.name in stable and not node.decorator_list}
    if owner.name not in stable or owner.decorator_list or '__init__' not in bindings(owner, source.path)[1]:
        return ()
    initializers = [node for node in owner.body if isinstance(node, ast.FunctionDef) and node.name == '__init__'
                    and not node.decorator_list]
    if len(initializers) != 1:
        return ()
    initializer, = initializers
    _, _, local = bindings(initializer, source.path)
    matches = {}
    for statement in initializer.body:
        if isinstance(statement, (ast.Return, ast.Raise)):
            break
        if (call := expression_call(statement)) is None or (target := dotted(call.func)) in local:
            continue
        writer = definitions.get(target)
        if writer is None:
            continue
        _, writer_stable, writer_locals = bindings(writer, source.path)
        for block in writer.body:
            if isinstance(block, (ast.Return, ast.Raise)):
                break
            if not isinstance(block, ast.With) or len(block.items) != 1:
                continue
            item, = block.items
            context = item.context_expr
            receiver = dotted(item.optional_vars)
            if (not isinstance(item.optional_vars, ast.Name) or receiver not in writer_stable
                    or not isinstance(context, ast.Call) or (target := dotted(context.func)) in writer_locals):
                continue
            provider = definitions.get(target)
            if provider is None or not enables_connection_setting(provider, source, setting):
                continue
            if len(block.body) != 1:
                continue
            sql = literal_method(expression_call(block.body[0]), receiver, {'execute', 'executescript'})
            if sql and has_schema_keys(sql, constraints):
                matches[provider.name, writer.name] = [(provider.name, source, provider), (writer.name, source, writer)]
    return next(iter(matches.values())) if len(matches) == 1 else ()
