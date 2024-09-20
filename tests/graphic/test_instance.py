import shutil

from onto_tool import onto_tool
import glob
import pydot
import pytest


def test_local_instance(tmp_path):
    onto_tool.main([
        'graphic', '--predicate-threshold', '0', '--data',
        '-t', 'Local Instance Data',
        '--no-image',
        '-o', f'{tmp_path}/test_instance',
        'tests/graphic/domain_ontology.ttl',
        'tests/graphic/upper_ontology.ttl',
        'tests/graphic/instance_data.ttl'
    ])
    (instance_graph,) = pydot.graph_from_dot_file(f'{tmp_path}/test_instance.dot')
    edges = list(sorted((e.get_source(), e.get_destination()) for e in instance_graph.get_edges()))
    assert edges == [
        ('"http://example.com/Student"', '"http://example.com/Person"'),
        ('"http://example.com/Teacher"', '"http://example.com/School"'),
        ('"http://example.com/Teacher"', '"http://example.com/Student"')
    ]


def test_remote_instance(tmp_path, sparql_endpoint):
    repo_uri = 'https://my.rdfdb.com/repo/sparql'
    rdf_files = ['tests/graphic/domain_ontology.ttl',
                 'tests/graphic/upper_ontology.ttl',
                 'tests/graphic/instance_data.ttl']
    sparql_endpoint(repo_uri, rdf_files)

    onto_tool.main([
        'graphic', '--predicate-threshold', '0', '--data',
        '--endpoint', f'{repo_uri}',
        '-t', 'Remote Instance Data',
        '--no-image',
        '-o', f'{tmp_path}/test_instance'
    ])
    (instance_graph,) = pydot.graph_from_dot_file(f'{tmp_path}/test_instance.dot')
    edges = list(sorted((e.get_source(), e.get_destination()) for e in instance_graph.get_edges()))
    assert edges == [
        ('"http://example.com/Student"', '"http://example.com/Person"'),
        ('"http://example.com/Teacher"', '"http://example.com/School"'),
        ('"http://example.com/Teacher"', '"http://example.com/Student"')
    ]


def test_multi_language(tmp_path):
    onto_tool.main([
        'graphic', '--predicate-threshold', '0', '--data',
        '-t', 'Multi Language Labels',
        '--no-image',
        '-o', f'{tmp_path}/test_multi_lingual_en',
        'tests/graphic/multi_language.ttl'
    ])
    (instance_graph,) = pydot.graph_from_dot_file(f'{tmp_path}/test_multi_lingual_en.dot')
    edges = list(sorted((e.get_source(), e.get_label(), e.get_destination()) for e in instance_graph.get_edges()))
    assert edges == [
        ('"http://example.com/Person"', 'likes', '"http://example.com/Dessert"')
    ]

    onto_tool.main([
        'graphic', '--predicate-threshold', '0', '--data',
        '-t', 'Multi Language Labels',
        '--no-image', '--label-language', 'fr',
        '-o', f'{tmp_path}/test_multi_lingual_fr',
        'tests/graphic/multi_language.ttl'
    ])
    (instance_graph,) = pydot.graph_from_dot_file(f'{tmp_path}/test_multi_lingual_fr.dot')
    edges = list(sorted((e.get_source(), e.get_label(), e.get_destination()) for e in instance_graph.get_edges()))
    assert edges == [
        ('"http://example.com/Person"', 'aime', '"http://example.com/Dessert"')
    ]


def test_inheritance(tmp_path):
    onto_tool.main([
                       'graphic', '--predicate-threshold', '0', '--data',
                       '-t', 'Inheritance is Difficult',
                       '--no-image',
                       '-o', f'{tmp_path}/test_inheritance',
                       'tests/graphic/inheritance_hierarchy.ttl'
                   ])
    (instance_graph,) = pydot.graph_from_dot_file(f'{tmp_path}/test_inheritance.dot')
    edges = list(sorted((e.get_source(), e.get_label() or '', e.get_destination()) for e in instance_graph.get_edges()))
    assert edges == [
        ('"http://example.org/Person"', 'memberOf', '"http://example.org/Organization"'),
        ('"http://example.org/Professor"', '', '"http://example.org/Person"'),
        ('"http://example.org/Professor"', 'memberOf', '"http://example.org/SocialClub"'),
        ('"http://example.org/Professor"', 'residesAt', '"http://example.org/SingleFamilyHome"'),
        ('"http://example.org/Student"', '', '"http://example.org/Person"'),
        ('"http://example.org/Student"', 'memberOf', '"http://example.org/Fraternity"'),
        ('"http://example.org/Student"', 'residesAt', '"http://example.org/Apartment"')
    ]
    assert 'age' in instance_graph.get_node('"http://example.org/Person"')[0].get_label()
    assert 'age' not in instance_graph.get_node('"http://example.org/Student"')[0].get_label()


def test_verify_construct(caplog, tmp_path):
    onto_tool.main([
                       'graphic', '--data',
                       '-t', 'Local Instance Data',
                       '--no-image',
                       '-o', f'{tmp_path}/test_instance'
                   ] + glob.glob('tests/graphic/*_ontology.ttl'))
    logs = caplog.text
    assert 'No data found' in logs


def test_concentration(tmp_path):
    # First, with concentration
    onto_tool.main([
        'graphic', '--predicate-threshold', '0', '--data',
        '--debug',
        '-t', 'Looney Tunes',
        '--no-image',
        '-o', f'{tmp_path}/concentration',
        'tests/graphic/concentration.ttl'
    ])
    (instance_graph,) = pydot.graph_from_dot_file(f'{tmp_path}/concentration.dot')
    assert 1 == sum(1 for e in instance_graph.get_edges() if e.get_label() == 'playsWith')

    # Then, without
    onto_tool.main([
        'graphic', '--predicate-threshold', '0', '--data',
        '-t', 'Looney Tunes',
        '--no-image',
        '--link-concentrator-threshold', '0',
        '-o', f'{tmp_path}/concentration',
        'tests/graphic/concentration.ttl'
    ])
    (instance_graph,) = pydot.graph_from_dot_file(f'{tmp_path}/concentration.dot')
    assert 4 == sum(1 for e in instance_graph.get_edges() if e.get_label() == 'playsWith')


def test_shacl_instances(tmp_path):
    onto_tool.main([
        'graphic', '--predicate-threshold', '0', '--data',
        '-t', 'Local Instance Data',
        '--no-image',
        '-o', f'{tmp_path}/test_instance',
        'tests/graphic/domain_ontology.ttl',
        'tests/graphic/upper_ontology.ttl',
        'tests/graphic/instance_data.ttl'
    ])
    (instance_graph,) = pydot.graph_from_dot_file(f'{tmp_path}/test_instance.dot')
    edges = list(sorted((e.get_source(), e.get_destination()) for e in instance_graph.get_edges()))
    shacl_namespace = "http://www.w3.org/ns/shacl#"
    shacl_edges = [edge for edge in edges if any(shacl_namespace in part for part in edge)]
    assert 0 == len(shacl_edges)


def test_special_class_labels(tmp_path):
    onto_tool.main([
        'graphic', '--predicate-threshold', '0', '--data',
        '-t', 'Special Class Labels',
        '--no-image',
        '-o', f'{tmp_path}/test_special_labels',
        'tests/graphic/special_class_instances.ttl'
    ])
    (instance_graph,) = pydot.graph_from_dot_file(f'{tmp_path}/test_special_labels.dot')
    # Class with data properties uses an HTML-like label, which must be HTML-escaped
    (foo_bar,) = instance_graph.get_node('"http://example.com/Foo%26Bar"')
    assert '>Foo &amp; Bar</font>' in foo_bar.get('label')
    # Class without data properties uses a plain quoted label
    (special,) = instance_graph.get_node('"http://example.com/Special"')
    assert special.get('label') == '"A | {B} <C> \\"D\\""'
    edges = [(e.get_source(), e.get_destination()) for e in instance_graph.get_edges()]
    assert edges == [('"http://example.com/Foo%26Bar"', '"http://example.com/Special"')]


@pytest.mark.skipif(shutil.which('dot') is None, reason='graphviz not installed')
def test_special_class_labels_render(tmp_path):
    onto_tool.main([
        'graphic', '--predicate-threshold', '0', '--data',
        '-t', 'Special Class Labels',
        '--no-image',
        '-o', f'{tmp_path}/test_special_labels',
        'tests/graphic/special_class_instances.ttl'
    ])
    (instance_graph,) = pydot.graph_from_dot_file(f'{tmp_path}/test_special_labels.dot')
    # Graphviz fails on invalid labels, and renders the decoded text
    svg = instance_graph.create_svg().decode('utf-8')
    assert '>Foo &amp; Bar</text>' in svg
    assert '>A | {B} &lt;C&gt; &quot;D&quot;</text>' in svg
