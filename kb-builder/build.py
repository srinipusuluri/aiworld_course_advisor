"""Full KB build: extract -> normalize -> index -> graph -> verify."""
import extract, normalize, embed_index, graph, verify

if __name__ == "__main__":
    extract.main(); normalize.main(); embed_index.main(); graph.main(); verify.main()
