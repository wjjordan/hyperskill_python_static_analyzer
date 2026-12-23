# write your code here
import ast
from enum import Enum
import logging
import os
import re
import sys

logger = logging.getLogger(__name__)
logging.basicConfig(stream=sys.stdout, level=logging.DEBUG)

MAX_LINE_LENGTH = 79
INDENT_REGEX = re.compile('^( *)')
TODO_REGEX = re.compile('#.*?\\s+todo\\s?', re.IGNORECASE)
PYTHON_SOURCE_REGEX = re.compile('.*?\\.py$')
CLASS_FUN_REGEX = re.compile('^\\s*(class|def)(\\s+)(\\w+).*:\\s*$')
UPPER_CASE_REGEX = re.compile('[A-Z]')
SNAKE_CASE_REGEX = re.compile('^[_a-z0-9]+$')
CAMEL_CASE_REGEX = re.compile('^[A-Z][a-zA-Z0-9]*$')
LINE_NUMBER_REGEX = re.compile('Line (\\d+):')


class Faults(Enum):
    PATH_NOT_FOUND = ('ENOENT', 'Path not found')
    FILE_NOT_FOUND = ('ENOENT', 'File not found')
    DIR_NOT_FOUND = ('ENOENT', 'Directory not found')
    NO_PYTHON_FILES = ('Error:', 'No Python files found')
    MISSED_CHECK = ('Error:', 'Missed check')
    LINE_TOO_LONG = ('S001', 'Source line too long')
    BAD_INDENT = ('S002', 'Indentation is not a multiple of four spaces')
    FINAL_SEMICOLON = ('S003', 'Unnecessary semicolon after a statement')
    TOO_FEW_SPACES = ('S004', 'Fewer than two spaces before an inline comment')
    TODO_FOUND = ('S005', 'TODO marker found')
    EXTRA_LINES = ('S006', 'More than two blank lines above a code line')
    EXTRA_SPACES_AFTER_CLASS = ('S007', "Extra spaces after 'class'")
    EXTRA_SPACES_AFTER_DEF = ('S007', "Extra spaces after 'def'")
    CLASS_NAME_CASE = ('S008', 'Class name should be in CamelCase')
    FUN_NAME_CASE = ('S009', 'Function name should be in snake_case')
    ARG_NAME_CASE = ('S010', 'Argument name should be in snake_case')
    VAR_NAME_CASE = ('S011', 'Variable name should be in snake_case')
    DEFAULT_ARG_MUTABLE = (
                           'S012',
                           'The value of a default argument is mutable'
                          )

    def build_report(self) -> str:
        return ' '.join([*self.value])


fault_list = []
ast_faults = {}
visited_defs = []
visited_vars = []


def print_fault(fault, path=None, line_number=None, additional_text=None):
    global fault_list
    report_string = (f'{'' if path is None else path + ': '}'
                     f'{'' if line_number is None
                           else 'Line ' + str(line_number) + ': '}'
                     f'{fault.build_report()}'
                     f'{': ' + additional_text if additional_text else ''}'
                    )
    return report_string


class FunctionDefChecker(ast.NodeVisitor):
    def visit_FunctionDef(self, node):
        global ast_faults
        global visited_defs
        if node.name not in visited_defs:
            if not SNAKE_CASE_REGEX.match(node.name):
                report = print_fault(Faults.FUN_NAME_CASE,
                                     line_number=node.lineno,
                                     additional_text=node.name
                                    )
                if node.lineno not in ast_faults.keys():
                    ast_faults[node.lineno] = []
                if report not in ast_faults[node.lineno]:
                    ast_faults[node.lineno].append(report)

            mutables = [ast.List, ast.Dict, ast.Set]
            default_args = node.args.kw_defaults.copy()
            default_args.extend(node.args.defaults)
            for arg in default_args:
                for mutable in mutables:
                    if isinstance(arg, mutable):
                        report = print_fault(Faults.DEFAULT_ARG_MUTABLE,
                                             line_number=node.lineno
                                            )
                        if node.lineno not in ast_faults.keys():
                            ast_faults[node.lineno] = []
                        if report not in ast_faults[node.lineno]:
                            ast_faults[node.lineno].append(report)
                        break

            na = node.args
            arg_names = []
            if na.posonlyargs:
                arg_names = na.posonlyargs.copy()
            if na.args:
                arg_names.extend(na.args)
            if na.kwonlyargs:
                arg_names.extend(na.kwonlyargs)
            if na.vararg:
                arg_names.append(na.vararg)
            if na.kwarg:
                arg_names.append(na.kwarg)
            for arg in arg_names:
                if not SNAKE_CASE_REGEX.match(arg.arg):
                    report = print_fault(Faults.ARG_NAME_CASE,
                                         line_number = node.lineno,
                                         additional_text = arg.arg
                                         )
                    if node.lineno not in ast_faults.keys():
                        ast_faults[ node.lineno ] = [ ]
                    if report not in ast_faults[ node.lineno ]:
                        ast_faults[ node.lineno ].append(report)

            visited_defs.append(node.name)

        self.generic_visit(node)


class ClassDefChecker(ast.NodeVisitor):
    def visit_ClassDef(self, node):
        global ast_faults
        global visited_defs
        if node.name not in visited_defs:
            if not CAMEL_CASE_REGEX.match(node.name):
                report = print_fault(Faults.CLASS_NAME_CASE,
                                     line_number = node.lineno,
                                     additional_text = node.name
                                     )
                if node.lineno not in ast_faults.keys():
                    ast_faults[node.lineno] = []
                if report not in ast_faults[node.lineno]:
                    ast_faults[node.lineno].append(report)

            visited_defs.append(node.name)
        self.generic_visit(node)


class VarAssignmentChecker(ast.NodeVisitor):
    def visit_Name(self, node):
        global ast_faults
        global visited_vars
        if isinstance(node.ctx, ast.Store) and node.id not in visited_vars:
            if not SNAKE_CASE_REGEX.match(node.id):
                report = print_fault(Faults.VAR_NAME_CASE,
                                     line_number=node.lineno,
                                     additional_text=node.id
                                    )
                if node.lineno not in ast_faults.keys():
                    ast_faults[node.lineno] = []
                if report not in ast_faults[node.lineno]:
                    ast_faults[node.lineno].append(report)

            visited_vars.append(node.id)
        self.generic_visit(node)


def locate_inline_comment(text) -> (int|None):
    octothorpe_index = text.find('#')
    return octothorpe_index if octothorpe_index > 0 else None


def strip_comment(text) -> str:
    working_text = text.strip()
    octothorpe_index = locate_inline_comment(working_text)
    if octothorpe_index is not None and octothorpe_index > 0:
        working_text = working_text[:octothorpe_index - 1].strip()
    elif working_text[0] == '#':
        working_text = ''
    return working_text


def is_blank_line(text) -> bool:
    return text is None or len(text.strip()) == 0


def check_line_length(path, line_number, text):
    if len(text) > MAX_LINE_LENGTH:
        return print_fault(Faults.LINE_TOO_LONG,
                           path=path,
                           line_number=line_number
                          )
    else:
        return None


def check_indentation(path, line_number, text):
    m = INDENT_REGEX.search(text)
    if m is not None:
        if len(m.group(1)) % 4 != 0:
            return print_fault(Faults.BAD_INDENT,
                               path = path,
                               line_number = line_number
                              )
    return None


def check_terminal_semicolon(path, line_number, text):
    working_text = strip_comment(text)
    if working_text.endswith(';'):
        return print_fault(Faults.FINAL_SEMICOLON,
                           path=path,
                           line_number=line_number
                          )
    else:
        return None


def check_comment_spacing(path, line_number, text):
    working_text = text.strip()
    first_octothorpe = locate_inline_comment(working_text)
    number_of_spaces = 0
    fault = False
    if first_octothorpe is not None:
        if first_octothorpe > 0:
            for i in [first_octothorpe - 2, first_octothorpe - 1]:
                if i < 0:
                    fault = True
                    break
                if text[i] == ' ':
                    number_of_spaces += 1

            if number_of_spaces < 2:
                fault = True

        if fault:
            return print_fault(Faults.TOO_FEW_SPACES,
                               path = path,
                               line_number = line_number
                              )
    return None


def check_todo(path, line_number, text):
    working_text = text.strip()
    m = TODO_REGEX.search(working_text)
    if m is not None:
        return print_fault(Faults.TODO_FOUND,
                           path=path,
                           line_number=line_number
                          )
    else:
        return None


def check_spaces_after_name(path, line_number, thing, spacing, thing_name):
    if len(spacing) > 1:
        fault = Faults.EXTRA_SPACES_AFTER_CLASS if thing == 'class' \
            else Faults.EXTRA_SPACES_AFTER_DEF
        return print_fault(fault, path=path, line_number=line_number)
    else:
        return None


single_line_checks = [
    check_line_length,
    check_indentation,
    check_terminal_semicolon,
    check_comment_spacing,
    check_todo
]

name_checks = [
    check_spaces_after_name
]

ast_checks = [
    FunctionDefChecker,
    ClassDefChecker,
    VarAssignmentChecker
]

def check_file(source_file):
    global ast_faults
    global visited_defs
    global visited_vars
    visited_defs = []
    visited_vars = []
    file_fault_list = []
    line_faults = {}
    ast_faults = {}
    if not os.path.exists(source_file):
        file_fault_list.append(print_fault(Faults.FILE_NOT_FOUND,
                                           path=source_file
                                          ))
        return file_fault_list

    with open(source_file, 'r') as f:
        code = f.read()
        tree = ast.parse(code)
        lines = code.splitlines()

    # First, deal with line-by-line stuff
    line_number = 0
    consecutive_blank_lines = 0
    for line in lines:
        line_number += 1

        if is_blank_line(line):
            consecutive_blank_lines += 1
            continue
        else:
            for check in single_line_checks:
                report = check(source_file, line_number, line)
                if report is not None:
                    line_faults.setdefault(line_number, []).append(report)

            if consecutive_blank_lines > 2:
                report = print_fault(Faults.EXTRA_LINES,
                                path=source_file,
                                line_number=line_number
                               )
                line_faults.setdefault(line_number, []).append(report)

            consecutive_blank_lines = 0

            m = CLASS_FUN_REGEX.search(line)
            if m is not None:
                thing = m.group(1)
                spacing = m.group(2)
                thing_name = m.group(3)
                for check in name_checks:
                    report = check(source_file,
                                   line_number,
                                   thing,
                                   spacing,
                                   thing_name
                                  )
                    if report is not None:
                        line_faults.setdefault(line_number, []).append(report)

    for check in ast_checks:
        check().visit(tree)

    for fault_list in sorted(ast_faults.keys()):
        for fault in sorted(ast_faults[fault_list]):
            m = LINE_NUMBER_REGEX.search(fault)
            node_line_number = 0 if m is None else int(m.group(1))
            report = f'{source_file}: {fault}'
            line_faults.setdefault(node_line_number, []).append(report)

    for fault_list in sorted(line_faults.keys()):
        for fault in sorted(line_faults[fault_list]):
            file_fault_list.append(fault)


    return file_fault_list


source_path= sys.argv[1]
if not os.path.exists(source_path):
    fault_list.append(print_fault(Faults.PATH_NOT_FOUND, path=source_path))
else:
    file_list = []
    if os.path.isfile(source_path) and PYTHON_SOURCE_REGEX.search(source_path):
        file_list = [source_path]
    elif os.path.isdir(source_path):
        for dir_path, dir_names, file_names in os.walk(source_path):
            for file_name in file_names:
                if PYTHON_SOURCE_REGEX.search(file_name) is not None:
                    file_list.append(os.path.join(dir_path, file_name))
        file_list.sort()

    if len(file_list) == 0:
        fault_list.append(print_fault(Faults.NO_PYTHON_FILES))
    else:
        for python_file in file_list:
            file_fault_list = check_file(python_file)
            fault_list.extend(file_fault_list)

if len(fault_list) > 0:
    for fault in fault_list:
        print(fault)
