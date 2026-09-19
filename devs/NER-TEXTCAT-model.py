import spacy
from spacy.training import Example
import random

# 1. Crear un modelo vacío en español
nlp = spacy.blank("es")

# 2. Agregar AMBOS componentes al pipeline
ner = nlp.add_pipe("ner")
textcat = nlp.add_pipe("textcat")

# 3. Registrar las etiquetas de NER (Extracción interna)
ner.add_label("CONCEPTO")
ner.add_label("MONTO")

# 4. Registrar las etiquetas de TextCategorizer (Categoría global del gasto)
textcat.add_label("COMIDA")
textcat.add_label("TRANSPORTE")
textcat.add_label("SERVICIOS")

# 5. Datos de entrenamiento combinando "entities" y "cats"
TRAIN_DATA = [
    (
        "almuerzo con amigos en restaurante 150 pesos",
        {
            "entities": [(0, 34, "CONCEPTO"), (35, 44, "MONTO")],
            "cats": {"COMIDA": 1.0, "TRANSPORTE": 0.0, "SERVICIOS": 0.0}
        }
    ),
    (
        "Cena hamburguesa con queso 200 pesos",
        {
            "entities": [(0, 26, "CONCEPTO"), (27, 36, "MONTO")],
            "cats": {"COMIDA": 1.0, "TRANSPORTE": 0.0, "SERVICIOS": 0.0}
        }
    ),
    (
        "Uber al trabajo 120 mxn",
        {
            "entities": [(0, 15, "CONCEPTO"), (16, 23, "MONTO")],
            "cats": {"COMIDA": 0.0, "TRANSPORTE": 1.0, "SERVICIOS": 0.0}
        }
    ),
    (
        "viaje en taxi a casa por 80 pesos",
        {
            "entities": [(0, 20, "CONCEPTO"), (25, 33, "MONTO")],
            "cats": {"COMIDA": 0.0, "TRANSPORTE": 1.0, "SERVICIOS": 0.0}
        }
    ),
    (
        "Pago de internet 500 pesos",
        {
            "entities": [(0, 16, "CONCEPTO"), (17, 26, "MONTO")],
            "cats": {"COMIDA": 0.0, "TRANSPORTE": 0.0, "SERVICIOS": 1.0}
        }
    ),
    (
        "Pago del recibo de luz 899 pesos",
        {
            "entities": [(0, 14, "CONCEPTO"), (15, 24, "MONTO")],
            "cats": {"COMIDA": 0.0, "TRANSPORTE": 0.0, "SERVICIOS": 1.0}
        }
    ),
    (
        "45 almuerzo hamburguesa con queso",
        {
            "entities": [(2, 33, "CONCEPTO"), (0, 1, "MONTO")],
            "cats": {"COMIDA": 1.0, "TRANSPORTE": 0.0, "SERVICIOS": 0.0}
        }
    )
]

# 6. Inicializar el entrenamiento conjunto
optimizer = nlp.begin_training()

# 7. Bucle de entrenamiento (Epochs)
for epoch in range(40):
    random.shuffle(TRAIN_DATA)
    losses = {}
    
    for text, annotations in TRAIN_DATA:
        doc = nlp.make_doc(text)
        # Example empaqueta automáticamente tanto 'entities' como 'cats'
        example = Example.from_dict(doc, annotations)
        nlp.update([example], sgd=optimizer, losses=losses)
        
    print(f"Época {epoch+1:02d} -> Pérdida NER: {losses['ner']:.4f} | Pérdida TextCat: {losses['textcat']:.4f}")

# 8. Probar el modelo híbrido con frases nuevas
frases_prueba = [
    "Cena sushi con mi novia 450 pesos",
    "Didi al centro comercial 95 mxn",
    "Recibo del agua 300 pesos",
    "45 desayuno sandwich"
]

print("\n================ RESULTADOS ================")
for frase in frases_prueba:
    doc = nlp(frase)
    print(f"\nFrase original: '{frase}'")
    
    # Resultado de TextCategorizer (Obtener la categoría con mayor probabilidad)
    categoria_predicha = max(doc.cats, key=doc.cats.get)
    probabilidad = doc.cats[categoria_predicha]
    print(f"🔹 Categoría Gasto: {categoria_predicha} ({probabilidad*100:.1f}%)")
    
    # Resultado de NER
    print("🔹 Datos Extraídos:")
    if not doc.ents:
        print("  No se detectaron entidades.")
    for ent in doc.ents:
        print(f"  - [{ent.label_}]: '{ent.text}'")
