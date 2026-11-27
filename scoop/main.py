import sys 
import os
import argparse
import logging
import time
import datetime
from rdflib import Graph
from pyshacl import validate
import multiprocessing as mp
from scoop.SCOOP.shape_integration_priority import ShapeIntegrationPriority
from scoop.SCOOP.shape_integration_priority_r import ShapeIntegrationPriorityR
from scoop.SCOOP.shape_integration_all import ShapeIntegrationAll
from scoop.SCOOP.shape_adjustment_single import ShapeAdjustment

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.append(os.path.dirname(SCRIPT_DIR))
from scoop.SCOOP.shape_generator.rml2shacl.src.RML import *
from scoop.SCOOP.shape_generator.rml2shacl.src.RMLtoShacl import RMLtoSHACL
from scoop.SCOOP.shape_generator.rml2shacl.src.SHACL import *

from scoop.SCOOP.shape_generator.owl2shacl.src.OWLtoSHACL import translateFromUrl, translateFromFile, translateByJar, translateOntology, correctSHACL

# files that failed in one of the extraction or adjustment steps: (step, file, error)
FAILURES = []


def record_failure(step, file, exc):
    FAILURES.append((step, file, repr(exc)))
    logging.error("%s failed for %s: %s", step, file, exc, exc_info=True)
    print(f"Error: {step} failed for {file}: {exc!r}")


from scoop.SCOOP.shape_generator.xsd2shacl.src.XSDtoSHACL import XSDtoSHACL

def extract_shape_rml(rml_files, tempshacl_folder):
    shacl_files = []
    for i in range(len(rml_files)):
        mapping_file = rml_files[i]
        shacl_file = os.path.join(tempshacl_folder, f'rml{i}.ttl')
        try:
            print("Translating RML file ", mapping_file)
            RtoS = RMLtoSHACL()
            RtoS.evaluate_file(mapping_file,shacl_file)
            shacl_files.append(shacl_file)
        except Exception as e:
            record_failure("RML translation", mapping_file, e)
    print("=======Stored RML-driven SHACL shapes in ", shacl_files)
    return shacl_files


def extract_shape_ontology(owl_files, tempshacl_folder, astrea_method="api", ontology_shapes=None):
    """Translate the ontologies with Astrea, or, when ontology_shapes is given, use those
    pre-generated SHACL files as the ontology-driven shapes (one file per ontology, same order)."""
    shacl_files = []
    if ontology_shapes:
        for i, shape_file in enumerate(ontology_shapes):
            shacl_file = os.path.join(tempshacl_folder, f'owl{i}.ttl')
            try:
                # the same post-processing as for Astrea output (correctSHACL)
                correctSHACL(Graph().parse(shape_file, format='turtle')).serialize(destination=shacl_file, format='turtle')
                print("Using pre-generated ontology-driven shapes", shape_file)
                shacl_files.append(shacl_file)
            except Exception as e:
                record_failure("reading ontology shapes", shape_file, e)
        print("=======Stored ontology-driven SHACL shapes in ", shacl_files)
        return shacl_files
    for i in range(len(owl_files)):
        owl_file = owl_files[i]
        shacl_file = os.path.join(tempshacl_folder, f'owl{i}.ttl')
        try:
            if astrea_method == "jar-api":
                try:
                    translateOntology(owl_file, shacl_file, "jar")
                except Exception as e:
                    print(f"Error translating ontology to SHACL shape by JAR ({e!r}), trying REST API now")
                    translateOntology(owl_file, shacl_file, "api")
            else:
                translateOntology(owl_file, shacl_file, astrea_method)
            shacl_files.append(shacl_file)
        except Exception as e:
            record_failure(f"ontology translation ({astrea_method})", owl_file, e)
    print("=======Stored ontology-driven SHACL shapes in ", shacl_files)
    return shacl_files

def extract_shape_xsd(xsd_files, tempshacl_folder, rml_files=[]):
    # the post-adjustment accumulates state over the mapping files (shared subject templates
    # are matched to the shapes created for the first mapping that used them), so the files
    # are always processed in a canonical order
    rml_files = sorted(rml_files)
    shacl_files = []
    for i in range(len(xsd_files)):
        xsd_file = xsd_files[i]
        shacl_file = os.path.join(tempshacl_folder, f'xsd{i}.ttl')
        try:
            X2S = XSDtoSHACL()
            X2S.evaluate_file(xsd_file, shacl_file)
            if rml_files != []:
                print("Start adjusting shape")
                sa = ShapeAdjustment("xml")
                xsd_shape_g = Graph().parse(shacl_file, format='turtle')
                sa.parseRawDataSchemaShape(xsd_shape_g)
                for rml in rml_files:
                    try:
                        print("Adjusting shape :", rml)
                        rml_shape_g = Graph().parse(rml, format='turtle')
                        sa.parseRML(rml_shape_g)
                        sa.adjust(Graph()+xsd_shape_g)
                    except Exception as e:
                        record_failure("XSD shape adjustment", rml, e)
                sa.writeShapeToFile(shacl_file)
            shacl_files.append(shacl_file)
        except Exception as e:
            record_failure("XSD translation", xsd_file, e)
    print("=======Stored XSD-driven SHACL shapes in ", shacl_files)
    return shacl_files

def integrate_shapes(shapes, output_file, mode):
    shapes_graph = []
    # validation_shape_graph = Graph().parse("shacl-shacl.ttl", format="turtle")
    for shape in shapes:
        print("Start reading shape :", shape)
        try:
            g = Graph().parse(shape, format='turtle')
        except:
            print('Error reading shape :', shape)

        shapes_graph.append((g,shape))

    # Shape integration
    if mode == 'priority':
        print("Start integrating shapes with priority")
        start_time = time.time()
        shIn = ShapeIntegrationPriority(shapes_graph, output_file)
        shIn.integration()
        print('Shape integration took %s seconds', time.time() - start_time)
        print("Saved final file in ", output_file)

    elif mode == 'priorityR':
        print("Start integrating shapes with priority restricted")
        start_time = time.time()
        shIn = ShapeIntegrationPriorityR(shapes_graph, output_file)
        shIn.integration()
        print('Shape integration took %s seconds', time.time() - start_time)
        print("Saved final file in ", output_file)

    elif mode == 'all':
        print("Start integrating shapes with all")
        start_time = time.time()
        shIn = ShapeIntegrationAll(shapes_graph, output_file)
        shIn.integration()
        print('Shape integration took %s seconds', time.time() - start_time)
        print("Saved final file in ", output_file)

def extract_preliminary_shapes(args):
    tempshacl_folder = args.tempshacl_folder
    if not os.path.exists(tempshacl_folder):
        os.makedirs(tempshacl_folder)

    shapes = []

    for p in args.priority:
        if p == 'rml' and args.mappings:
            print("Start translating rml")
            rml_files = []
            for rml in args.mappings:
                if os.path.isdir(rml):
                    rml_files.extend([os.path.join(rml, f) for f in sorted(os.listdir(rml)) if f.endswith('.ttl')])
                else:
                    rml_files.append(rml)
            rml_shacl_files = extract_shape_rml(rml_files, tempshacl_folder)
            shapes.extend(rml_shacl_files)
            print("Finish translating rml")

        elif p == 'ontology' and (args.ontology or getattr(args, 'ontology_shapes', None)):
            print("Start translating ontology")
            owl_files = []
            for owl in args.ontology or []:
                if os.path.isdir(owl):
                    owl_files.extend([os.path.join(owl, f) for f in sorted(os.listdir(owl)) if f.endswith('.owl') or f.endswith('.ttl') or f.endswith('.rdf')])
                else:
                    owl_files.append(owl)
            owl_shacl_files = extract_shape_ontology(owl_files, tempshacl_folder, args.astrea, getattr(args, 'ontology_shapes', None))
            shapes.extend(owl_shacl_files)
            print("Finish translating ontology")

        elif p == 'xsd' and args.xsd:
            print("Start translating xsd")
            xsd_files = []
            for xsd in args.xsd:
                if os.path.isdir(xsd):
                    xsd_files.extend([os.path.join(xsd, f) for f in sorted(os.listdir(xsd)) if f.endswith('.xsd') or f.endswith('.xml')])
                else:
                    xsd_files.append(xsd)
     
            if args.xsd_rml:
                print("Start translating rml for post-adjustment of XSD-driven shape")
                xsd_rml_files = []
                for rml in args.xsd_rml:
                    if os.path.isdir(rml):
                        xsd_rml_files.extend([os.path.join(rml, f) for f in sorted(os.listdir(rml)) if f.endswith('.ttl') or f.endswith('.rml')])
                    else:
                        xsd_rml_files.append(rml)
                xsd_shacl_files = extract_shape_xsd(xsd_files, tempshacl_folder, xsd_rml_files)
            else:
                xsd_shacl_files = extract_shape_xsd(xsd_files, tempshacl_folder)
            shapes.extend(xsd_shacl_files)
            print("Finish translating xsd")
    return shapes

def extractShape4Parallel(input_files:tuple):
    file_type, files = input_files[0]
    tempshacl_folder = input_files[1]
    astrea_method = input_files[2] if len(input_files) > 2 else "api"
    ontology_shapes = input_files[3] if len(input_files) > 3 else None
    if file_type == 'rml':
        start_rml_time = time.time()
        shacl_files = extract_shape_rml(files, tempshacl_folder)
        print("RML2SHACL execution time: ", time.time() - start_rml_time)
        return ['rml', shacl_files]
    elif file_type == 'ontology':
        start_ontology_time = time.time()
        shacl_files = extract_shape_ontology(files, tempshacl_folder, astrea_method, ontology_shapes)
        print("OWL2SHACL execution time: ", time.time() - start_ontology_time)
        return ['ontology', shacl_files]
    elif file_type == 'xsd':
        files, rml_files = files
        start_xsd_time = time.time()
        shacl_files = extract_shape_xsd(files, tempshacl_folder, rml_files)
        print("XSD2SHACL execution time: ", time.time() - start_xsd_time)
        return ['xsd', shacl_files]

def extract_preliminary_shapes_parallel(args):
    shapes, rml_files, owl_files, xsd_files, xsd_rml_files = [], [], [], [], []
    tempshacl_folder = args.tempshacl_folder
    if not os.path.exists(tempshacl_folder):
        os.makedirs(tempshacl_folder)
    if args.mappings:      
        for rml in args.mappings:
            if os.path.isdir(rml):
                rml_files.extend([os.path.join(rml, f) for f in sorted(os.listdir(rml)) if f.endswith('.ttl')])
            else:
                rml_files.append(rml)
        shapes.append([('rml', rml_files), tempshacl_folder])

    if args.ontology or args.ontology_shapes:
        for owl in args.ontology or []:
            if os.path.isdir(owl):
                owl_files.extend([os.path.join(owl, f) for f in sorted(os.listdir(owl)) if f.endswith('.owl') or f.endswith('.ttl') or f.endswith('.rdf')])
            else:
                owl_files.append(owl)
        shapes.append([('ontology', owl_files), tempshacl_folder, args.astrea, args.ontology_shapes])

    if args.xsd:
        for xsd in args.xsd:
            if os.path.isdir(xsd):
                xsd_files.extend([os.path.join(xsd, f) for f in sorted(os.listdir(xsd)) if f.endswith('.xsd') or f.endswith('.xml')])
            else:
                xsd_files.append(xsd)
        if args.xsd_rml:
            for rml in args.xsd_rml:
                if os.path.isdir(rml):
                    xsd_rml_files.extend([os.path.join(rml, f) for f in sorted(os.listdir(rml)) if f.endswith('.ttl') or f.endswith('.rml')])
                else:
                    xsd_rml_files.append(rml)
        shapes.append([('xsd', (xsd_files, xsd_rml_files)), tempshacl_folder])
    
    # parallel
    mp_number = sum(1 for item in [args.mappings, args.ontology or args.ontology_shapes, args.xsd] if item)
    pool = mp.Pool(processes=mp_number)   
    print("Number of processes: ", mp_number)
    results = pool.map(extractShape4Parallel, shapes)
    pool.close()
    pool.join()

    shapes = []
    for p in args.priority:
        for result in results:
            if p == result[0]:
                shapes.extend(result[1])
    
    return shapes

def main(args=None):
    """Entry point used by fastapp.py: args is the list of command-line arguments"""
    parser = argparse.ArgumentParser(description='Shape Integration')
    parser.add_argument('--mode', type=str, help='integration mode: priority, priorityR, or all', default="priority")
    parser.add_argument('--parallel', type=bool, help='parallel mode: True or False', default=False)
    parser.add_argument('--priority', type=str, nargs='+', help='List of priority for integrating shapes from diverse sources', default=['rml', 'ontology', 'xsd'])
    parser.add_argument('--mappings', '-m', type=str, nargs='+', help='Path to folder or mapping files to be translated')
    parser.add_argument('--ontology', '-o', type=str, nargs='+', help='Path to folder or ontology files to be translated')
    parser.add_argument('--xsd', '-x', type=str, nargs='+', help='Path to folder or xsd file to be translated')
    parser.add_argument('--xsd_rml', '-xr', type=str, nargs='+', help='Path to folder or rml file for post-adjustment of XSD-driven shape')
    parser.add_argument('--output', '-ot', type=str, help='Output file', default='shape_integration.ttl')
    parser.add_argument('--astrea', type=str, choices=['jar-api', 'api', 'jar'], default='jar-api',
                        help='How ontologies are translated by Astrea: the bundled jar (needs Java) with the REST API as fallback (default), the REST API, or the jar only')
    parser.add_argument('--ontology_shapes', '-os', type=str, nargs='+',
                        help='Pre-generated ontology-driven SHACL files to use instead of calling Astrea (one per ontology)')
    parser.add_argument('--log', type=str, default='scoop.log', help='Log file for failures (default: scoop.log)')
    parser.add_argument('--tempshacl_folder', '-tf', type=str, help='Temp folder for storing preliminary shapes', default='temp')
    args = parser.parse_args(args)
    del FAILURES[:]  # the failures of this call only
    logging.basicConfig(filename=args.log, level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')

    total_start_time = time.time()
    if args.parallel:
        print("Start translating shapes in parallel...")
        shapes = extract_preliminary_shapes_parallel(args)
    else:
        print("Start translating shapes...")
        shapes = extract_preliminary_shapes(args)

    print("Start integrating shapes...")
    if not shapes and FAILURES:
        # nothing could be translated: report the reason to the caller instead of an empty graph
        raise RuntimeError("; ".join(f"{step} failed: {error}" for step, _, error in FAILURES))
    integrate_shapes(shapes, args.output, args.mode)

    total_end_time = time.time()    
    
    print(f"Failed files: {len(FAILURES)}")
    for step, file, error in FAILURES:
        print(f"  {step}: {file}: {error}")
    logging.info("Failed files: %d", len(FAILURES))
    print("Total time: ", total_end_time - total_start_time)


if __name__ == "__main__":
    main()
