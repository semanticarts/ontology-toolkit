import logging
import re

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
