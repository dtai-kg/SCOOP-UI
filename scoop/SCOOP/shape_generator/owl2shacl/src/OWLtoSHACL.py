import rdflib
import subprocess
import os
import requests


def translateFromUrl(ontology, output_file="output.ttl"):

    print("Start translating ontology url to SHACL shape by REST API", ontology)

    onto = {"ontologies": [ontology]}
    astrea_url = 'https://astrea.linkeddata.es/api/shacl/url'
    shacl_shape = requests.post(astrea_url, json = onto)

    graph = rdflib.Graph().parse(data=shacl_shape.text, format="turtle")
    graph = correctSHACL(graph)
    graph.serialize(destination=output_file, format='turtle')

    print("Saved SHACL shape to ", output_file)

def translateFromFile(ontology, output_file="output.ttl"):

    print("Start translating ontology file to SHACL shape by REST API", ontology)

    onto = {
    "ontology": rdflib.Graph().parse(ontology, format="turtle").serialize(format='turtle'),
    "serialisation": "TURTLE"
    }
    astrea_url = 'https://astrea.linkeddata.es/api/shacl/document'
    shacl_shape = requests.post(astrea_url, json = onto)
    graph = rdflib.Graph().parse(data=shacl_shape.text, format="turtle")
    graph = correctSHACL(graph)
    graph.serialize(destination=output_file, format='turtle')
    print("Saved SHACL shape to ", output_file)

SRC_DIR = os.path.dirname(os.path.abspath(__file__))
ASTREA_JAR = os.path.join(SRC_DIR, "Astrea2SHACL.jar")
ASTREA_KG = os.path.join(SRC_DIR, "Astrea-KG.ttl")


def translateByJar(ontology, output_file="output.ttl"):
    """Translate an ontology file with the bundled Astrea jar (requires a Java runtime)."""
    print("Start translating ontology to SHACL shape by JAR", ontology)

    subprocesscommand = ['java', '-jar', ASTREA_JAR, ASTREA_KG, os.path.abspath(ontology)]
    result = subprocess.check_output(subprocesscommand, stderr=subprocess.STDOUT, text=True)
    graphs = result.split('Astrea2SHACLGraphDelimiter\n')
    for item in graphs:
        if item != "":
            graph = rdflib.Graph()
            graph.parse(data=item, format="turtle")
            graph = correctSHACL(graph)
            graph.serialize(destination=output_file, format='turtle')

    print("Saved SHACL shape to ", output_file)


def translateOntology(ontology, output_file="output.ttl", method="api"):
    """Translate an ontology with the selected method: "api" (Astrea REST API, default) or "jar"
    (bundled Astrea jar). No silent fallback: a failing method raises."""
    if method == "jar":
        translateByJar(ontology, output_file)
    elif method == "api":
        translateFromFile(ontology, output_file)
    else:
        raise ValueError(f"Unknown Astrea method: {method}")
    print(f"Ontology {ontology} translated with Astrea method: {method}")

def correctSHACL(shape):
    print("Start fixing OOWL-driven SHACL shapes")
    shaclNS = rdflib.Namespace('http://www.w3.org/ns/shacl#')
    checkList = [shaclNS.nodeKind, shaclNS.datatype, shaclNS.minCount, shaclNS.maxCount, shaclNS.minExclusive, shaclNS.maxExclusive, shaclNS.minInclusive, shaclNS.maxInclusive, shaclNS.minLength, shaclNS.maxLength, shaclNS.pattern, shaclNS.flags, shaclNS.languageIn, shaclNS.uniqueLang, shaclNS.qualifiedMinCount, shaclNS.qualifiedMaxCount]
    checkLiteralList = [shaclNS.minCount, shaclNS.maxCount, shaclNS.minExclusive, shaclNS.maxExclusive, shaclNS.minInclusive, shaclNS.maxInclusive, shaclNS.minLength, shaclNS.maxLength, shaclNS.qualifiedMinCount, shaclNS.qualifiedMaxCount]

    identifiers = []
    for s in shape.subjects(rdflib.RDF.type,shaclNS.NodeShape):
        identifiers.append(s)
    for s in shape.subjects(rdflib.RDF.type,shaclNS.PropertyShape):
        identifiers.append(s)
    
    for constraint in checkList:
        for s in identifiers:
            temp = []
            for value in shape.objects(s,constraint):
                temp.append(value)
            if len(temp) > 1:
                for value in temp:
                    shape.remove((s,constraint,value))
    
    for s, p, o in shape.triples((None, None, shaclNS.PropertyShape)):
        path = shape.value(s, shaclNS.path)
        if not path:
            shape.remove((s, None, shaclNS.PropertyShape))
            # for s2, p2, o2 in shape.triples((s, None, None)):
            #     shape.remove((s2, p2, o2))
            # for s2, p2, o2 in shape.triples((None, None, s)):
            #     shape.remove((s2, p2, o2))
    return shape