import logging
import re
import subprocess
import sys

from onto_tool import onto_tool
import pydot
import pytest


def test_local_instance(tmp_path):
    onto_tool.main([
        'graphic',
        '-t', 'Local Ontology',
        '--no-image',
        '-o', f'{tmp_path}/test_schema',
        'tests/graphic/domain_ontology.ttl',
        'tests/graphic/upper_ontology.ttl',
        'tests/graphic/instance_data.ttl'
    ])
    (instance_graph,) = pydot.graph_from_dot_file(f'{tmp_path}/test_schema.dot')
    edges = list(sorted((e.get_source(), e.get_destination()) for e in instance_graph.get_edges()))
    assert edges == [
        ('"Domain"', '"Upper"'),
        ('"Instances"', '"Domain"')
    ]


_PREFIXES = """
@prefix owl: <http://www.w3.org/2002/07/owl#> .
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
@prefix : <http://example.com/> .
"""


def _schema_file(tmp_path, name, content):
    path = tmp_path / name
    path.write_text(_PREFIXES + content)
    return str(path)


def _render_schema(tmp_path, *files):
    output = tmp_path / 'split_schema'
    onto_tool.main(['graphic', '--schema', '--no-image', '-o', str(output), *files])
    (schema_graph,) = pydot.graph_from_dot_file(f'{output}.dot')
    return schema_graph


@pytest.mark.parametrize('fragment_first', [False, True])
def test_split_ontology_definition(tmp_path, caplog, fragment_first):
    ontology = _schema_file(tmp_path, 'ontology.ttl', """
        :A a owl:Ontology; owl:imports :B .
        :Existing a owl:Class .
        :B rdfs:label "Imported ontology" .
    """)
    fragment = _schema_file(tmp_path, 'entities.ttl', """
        :New a owl:Class; rdfs:isDefinedBy :A; rdfs:label "New class" .
        :prop a owl:ObjectProperty; rdfs:isDefinedBy :A .
        :value a owl:DatatypeProperty; rdfs:isDefinedBy :A .
        :annotation a owl:AnnotationProperty; rdfs:isDefinedBy :A .
        :individual a :New; rdfs:isDefinedBy :A .
    """)
    files = [fragment, ontology] if fragment_first else [ontology, fragment]
    graph = _render_schema(tmp_path, *files)
    (node,) = graph.get_node('"A"')
    fields = node.get('label').strip('"')[1:-1].split('|')
    assert set(fields[1].split('\\l')) == {'Existing', 'New class'}
    assert fields[2:6] == ['prop', 'value', 'annotation', 'individual']
    assert [(e.get_source(), e.get_destination()) for e in graph.get_edges()] == [('"A"', '"B"')]
    assert not [r for r in caplog.records if r.levelno >= logging.WARNING]


def test_fragment_with_multiple_ontologies_and_unresolved_entities(tmp_path, caplog):
    fragment = _schema_file(tmp_path, 'entities.ttl', """
        :ClassA a owl:Class; rdfs:isDefinedBy :A .
        :ClassB a owl:Class; rdfs:isDefinedBy :B .
        :Orphan a owl:Class .
        :Missing a owl:Class; rdfs:isDefinedBy :MissingOntology .
    """)
    onto_a = _schema_file(tmp_path, 'a.ttl', ':A a owl:Ontology .')
    onto_b = _schema_file(tmp_path, 'b.ttl', ':B a owl:Ontology .')
    graph = _render_schema(tmp_path, fragment, onto_a, onto_b)
    (a,) = graph.get_node('"A"')
    (b,) = graph.get_node('"B"')
    assert a.get('label').strip('"')[1:-1].split('|')[1] == 'ClassA'
    assert b.get('label').strip('"')[1:-1].split('|')[1] == 'ClassB'
    assert fragment in caplog.text
    assert 'owl:Ontology' in caplog.text
    assert 'rdfs:isDefinedBy' in caplog.text
    assert 'Orphan' in caplog.text
    assert 'MissingOntology' in caplog.text


def test_missing_ontology_declaration(tmp_path, caplog):
    source = _schema_file(tmp_path, 'undeclared.ttl', ':Orphan a owl:Class .')
    graph = _render_schema(tmp_path, source)
    assert not graph.get_node('"Orphan"')
    assert source in caplog.text
    assert 'owl:Ontology' in caplog.text


def _schema_classes(graph, name):
    (node,) = graph.get_node(f'"{name}"')
    field = node.get('label').strip('"')[1:-1].split('|')[1]
    return set(field.split('\\l')) if field else set()


@pytest.mark.parametrize('fragment_first', [False, True])
def test_repeated_ontology_declaration(tmp_path, caplog, fragment_first):
    first = _schema_file(tmp_path, 'first.ttl', """
        :A a owl:Ontology; owl:imports :B .
        :One a owl:Class .
    """)
    second = _schema_file(tmp_path, 'second.ttl', """
        :A a owl:Ontology; owl:imports :B; owl:imports :C .
        :Two a owl:Class .
    """)
    fragment = _schema_file(tmp_path, 'fragment.ttl', """
        :Three a owl:Class; rdfs:isDefinedBy :A .
        :One a owl:Class; rdfs:isDefinedBy :A .
    """)
    files = [fragment, second, first] if fragment_first else [first, second, fragment]
    graph = _render_schema(tmp_path, *files)
    assert _schema_classes(graph, 'A') == {'One', 'Two', 'Three'}
    (node,) = graph.get_node('"A"')
    assert 'first.ttl' in node.get('label') and 'second.ttl' in node.get('label')
    assert sorted((e.get_source(), e.get_destination()) for e in graph.get_edges()) == [
        ('"A"', '"B"'), ('"A"', '"C"')]
    assert not [r for r in caplog.records if r.levelno >= logging.WARNING]


@pytest.mark.parametrize('reverse', [False, True])
def test_type_and_definition_link_and_label_in_different_files(tmp_path, caplog, reverse):
    declaration = _schema_file(tmp_path, 'declaration.ttl', ':A a owl:Ontology .')
    type_file = _schema_file(tmp_path, 'type.ttl', ':ClassA a owl:Class .')
    link_file = _schema_file(tmp_path, 'link.ttl', ':ClassA rdfs:isDefinedBy :A .')
    label_file = _schema_file(tmp_path, 'label.ttl', ':ClassA rdfs:label "Found across files" .')
    files = [declaration, type_file, link_file, label_file]
    graph = _render_schema(tmp_path, *(reversed(files) if reverse else files))
    assert _schema_classes(graph, 'A') == {'Found across files'}
    assert not [r for r in caplog.records if r.levelno >= logging.WARNING]


def test_two_ontology_declarations_in_one_file(tmp_path, caplog):
    combined = _schema_file(tmp_path, 'combined.ttl', """
        :A a owl:Ontology; owl:imports :B .
        :B a owl:Ontology; owl:imports :C .
        :ClassA a owl:Class; rdfs:isDefinedBy :A .
        :ClassB a owl:Class; rdfs:isDefinedBy :B .
        :Ambiguous a owl:Class .
    """)
    fragment = _schema_file(tmp_path, 'fragment.ttl', """
        :ExtraB a owl:Class; rdfs:isDefinedBy :B .
    """)
    graph = _render_schema(tmp_path, combined, fragment)
    assert _schema_classes(graph, 'A') == {'ClassA'}
    assert _schema_classes(graph, 'B') == {'ClassB', 'ExtraB'}
    assert sorted((e.get_source(), e.get_destination()) for e in graph.get_edges()) == [
        ('"A"', '"B"'), ('"B"', '"C"')]
    assert combined in caplog.text and 'Ambiguous' in caplog.text
    assert 'rdfs:isDefinedBy' in caplog.text


def test_warning_is_actionable_and_aggregated(tmp_path, caplog):
    source = _schema_file(tmp_path, 'unbound.ttl', """
        :OrphanA a owl:Class .
        :OrphanB a owl:Class .
        :Missing a owl:Class; rdfs:isDefinedBy :Absent .
    """)
    empty = _schema_file(tmp_path, 'empty.ttl', '')
    _render_schema(tmp_path, source, empty)
    warnings = [r.message for r in caplog.records if r.levelno >= logging.WARNING]
    for path in (source, empty):
        (message,) = [m for m in warnings if path in m]
        assert 'a owl:Ontology' in message
        assert 'rdfs:isDefinedBy' in message
    assert 'OrphanA' in caplog.text and 'OrphanB' in caplog.text and 'Absent' in caplog.text


def test_different_ontologies_in_same_basename_files(tmp_path):
    (tmp_path / 'one').mkdir()
    (tmp_path / 'two').mkdir()
    first = _schema_file(tmp_path / 'one', 'same.ttl',
                         ':A a owl:Ontology . :One a owl:Class .')
    second = _schema_file(tmp_path / 'two', 'same.ttl',
                          ':B a owl:Ontology . :Two a owl:Class .')
    graph = _render_schema(tmp_path, first, second)
    assert _schema_classes(graph, 'A') == {'One'}
    assert _schema_classes(graph, 'B') == {'Two'}


def test_explicit_shared_membership_does_not_copy_other_entities(tmp_path, caplog):
    combined = _schema_file(tmp_path, 'combined.ttl', """
        :A a owl:Ontology .
        :B a owl:Ontology .
        :Shared a owl:Class; rdfs:isDefinedBy :A, :B, :Absent .
        :OnlyA a owl:Class; rdfs:isDefinedBy :A .
        :OnlyB a owl:Class; rdfs:isDefinedBy :B .
    """)
    graph = _render_schema(tmp_path, combined)
    assert _schema_classes(graph, 'A') == {'Shared', 'OnlyA'}
    assert _schema_classes(graph, 'B') == {'Shared', 'OnlyB'}
    assert 'Absent' in caplog.text


def test_annotation_file_does_not_change_implicit_ownership(tmp_path, caplog):
    first = _schema_file(tmp_path, 'a.ttl', ':A a owl:Ontology . :One a owl:Class .')
    second = _schema_file(tmp_path, 'b.ttl', ':B a owl:Ontology . :One rdfs:label "One label" .')
    graph = _render_schema(tmp_path, first, second)
    assert _schema_classes(graph, 'A') == {'One label'}
    assert _schema_classes(graph, 'B') == set()
    assert not [r for r in caplog.records if r.levelno >= logging.WARNING]


def test_versioned_definition_links(tmp_path, caplog):
    declaration = _schema_file(tmp_path, 'versioned.ttl', """
        :A a owl:Ontology; owl:versionIRI :VersionA .
        :One a owl:Class; rdfs:isDefinedBy :VersionA .
    """)
    fragment = _schema_file(tmp_path, 'fragment.ttl', ':Two a owl:Class; rdfs:isDefinedBy :VersionA .')
    graph = _render_schema(tmp_path, fragment, declaration)
    assert _schema_classes(graph, 'A') == {'One', 'Two'}
    assert not [r for r in caplog.records if r.levelno >= logging.WARNING]


def test_ambiguous_versioned_definition_is_not_guessed(tmp_path, caplog):
    declarations = _schema_file(tmp_path, 'ambiguous.ttl', """
        :A a owl:Ontology; owl:versionIRI :Version .
        :B a owl:Ontology; owl:versionIRI :Version .
        :One a owl:Class; rdfs:isDefinedBy :Version .
    """)
    graph = _render_schema(tmp_path, declarations)
    assert _schema_classes(graph, 'A') == _schema_classes(graph, 'B') == set()
    assert 'One' in caplog.text and 'Version' in caplog.text


@pytest.mark.parametrize('debug', [False, True])
def test_missing_ontology_cli_warning(tmp_path, debug):
    source = _schema_file(tmp_path, 'missing.ttl', ':Orphan a owl:Class .')
    output = tmp_path / 'cli_schema'
    # Exercise the same run_tool entry point used by the installed script.
    result = subprocess.run(
        [sys.executable, '-c', 'from onto_tool.onto_tool import run_tool; run_tool()',
         'graphic', *(['--debug'] if debug else []), '--schema', '--no-image',
         '-o', str(output), source],
        capture_output=True, text=True, check=False)
    assert result.returncode == 0
    assert source in result.stderr
    assert 'a owl:Ontology' in result.stderr and 'rdfs:isDefinedBy' in result.stderr
    assert 'Traceback' not in result.stderr
    (graph,) = pydot.graph_from_dot_file(f'{output}.dot')
    assert not graph.get_node('"Orphan"')


def test_unrelated_rdf_error_still_propagates_through_cli(tmp_path):
    source = tmp_path / 'malformed.ttl'
    source.write_text('this is not valid Turtle')
    result = subprocess.run(
        [sys.executable, '-c', 'from onto_tool.onto_tool import run_tool; run_tool()',
         'graphic', '--debug', '--schema', '--no-image', '-o', str(tmp_path / 'malformed'), str(source)],
        capture_output=True, text=True, check=False)
    assert result.returncode != 0
    assert 'Traceback' in result.stderr
    assert not (tmp_path / 'malformed.dot').exists()


def test_unloaded_reference_preserves_single_declared_file(tmp_path, caplog):
    source = _schema_file(tmp_path, 'declared.ttl', """
        :A a owl:Ontology .
        :Local a owl:Class .
        :Foreign a owl:Class; rdfs:isDefinedBy :Unloaded .
    """)
    fragment = _schema_file(tmp_path, 'fragment.ttl', """
        :Unassociated a owl:Class; rdfs:isDefinedBy :Unloaded .
    """)
    graph = _render_schema(tmp_path, fragment, source)
    # The containing file provided this implicit membership before the fix.
    # A fragment without any declaration still cannot be assigned by guessing.
    assert _schema_classes(graph, 'A') == {'Local', 'Foreign'}
    assert 'Unloaded' in caplog.text
    assert 'retaining containing ontology' in caplog.text
    assert fragment in caplog.text


def test_urn_imports(tmp_path):
    onto_tool.main([
        'graphic',
        '-t', 'URN Ontology',
        '--no-image',
        '-o', f'{tmp_path}/test_urn',
        'tests/graphic/urn_importing.ttl',
        'tests/graphic/urn_imported.ttl'
    ])
    (schema_graph,) = pydot.graph_from_dot_file(f'{tmp_path}/test_urn.dot')
    # URN names contain ':', which must not be parsed as a node:port separator
    edges = [(e.get_source(), e.get_destination()) for e in schema_graph.get_edges()]
    assert edges == [('"urn:example:importing"', '"urn:example:imported"')]


def test_special_class_name(tmp_path):
    onto_tool.main([
        'graphic', '--schema',
        '-t', 'Special Class Name',
        '--no-image',
        '-o', f'{tmp_path}/test_special',
        'tests/graphic/special_class_name.ttl'
    ])
    (schema_graph,) = pydot.graph_from_dot_file(f'{tmp_path}/test_special.dot')
    (ontology_node,) = schema_graph.get_node('"special"')
    # Fields are separated by unescaped '|', class labels are in the second field
    fields = re.split(r'(?<!\\)\|', ontology_node.get('label').strip('"')[1:-1])
    assert sorted(fields[1].split('\\l')) == [
        'A \\| \\{B\\} \\<C\\> \\"D\\"',
        'Baz',
        'Foo & Bar',
        'Multilingual'
    ]


def test_remote_instance(tmp_path, sparql_endpoint):
    repo_uri = 'https://my.rdfdb.com/repo/sparql'
    rdf_files = ['tests/graphic/domain_ontology.ttl',
                 'tests/graphic/upper_ontology.ttl',
                 'tests/graphic/instance_data.ttl']
    sparql_endpoint(repo_uri, rdf_files)

    onto_tool.main([
        'graphic',
        '--endpoint', f'{repo_uri}',
        '-t', 'Remote Ontology',
        '--no-image',
        '-o', f'{tmp_path}/test_schema'
    ])
    (instance_graph,) = pydot.graph_from_dot_file(f'{tmp_path}/test_schema.dot')
    edges = list(sorted((e.get_source(), e.get_destination()) for e in instance_graph.get_edges()))
    assert edges == [
        ('"Domain"', '"Upper"'),
        ('"Instances"', '"Domain"')
    ]


def test_remote_graphs(tmp_path, sparql_endpoint):
    repo_uri = 'https://my.rdfdb.com/repo/sparql'
    rdf_files = ['tests/graphic/domain_ontology.trig',
                 'tests/graphic/upper_ontology.trig',
                 'tests/graphic/instance_data.trig']
    sparql_endpoint(repo_uri, rdf_files)

    onto_tool.main([
        'graphic', '--single-ontology-graphs',
        '--endpoint', f'{repo_uri}',
        '-t', 'Remote Ontology',
        '--no-image',
        '-o', f'{tmp_path}/test_schema'
    ])
    (instance_graph,) = pydot.graph_from_dot_file(f'{tmp_path}/test_schema.dot')
    edges = list(sorted((e.get_source(), e.get_destination()) for e in instance_graph.get_edges()))
    assert edges == [
        ('"Domain"', '"Upper"'),
        ('"Instances"', '"Domain"')
    ]
