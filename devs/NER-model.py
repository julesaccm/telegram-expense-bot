"""
Script para clasificar frases cortas relativas a finanzas personales con la
librería spaCy
"""

import spacy
from spacy.training import Example
import random
import json

# 1. Crear un modelo vacío en español
nlp = spacy.blank("es")

# 2. Agregar el componente TextCategorizer al pipeline
textcat = nlp.add_pipe("textcat")

# 3. Añadir las etiquetas (clases) que queremos predecir
textcat.add_label("COMIDA")
textcat.add_label("TRANSPORTE")

# 4. Datos de entrenamiento (Frase, {Etiquetas})
TRAIN_DATA = [
    ("Helado de chocolate", {"cats": {"COMIDA": 1.0, "TRANSPORTE": 0.0}}),
    ("Desayuno sandwich con jamón", {"cats": {"COMIDA": 1.0, "TRANSPORTE": 0.0}}),
    ("Almuerzo hamburguesa con queso", {"cats": {"COMIDA": 1.0, "TRANSPORTE": 0.0}}),
    ("Gasolina regular", {"cats": {"COMIDA": 0.0, "TRANSPORTE": 1.0}}),
    ("Uber a casa", {"cats": {"COMIDA": 0.0, "TRANSPORTE": 1.0}}),
    ("Pasaje de autobús", {"cats": {"COMIDA": 0.0, "TRANSPORTE": 1.0}}),
]

# 5. Inicializar el entrenamiento
optimizer = nlp.begin_training()

# 6. Bucle de entrenamiento (Epochs)
for epoch in range(20):
    random.shuffle(TRAIN_DATA)
    losses = {}
    
    # Crear minilotes de ejemplos
    for text, annotations in TRAIN_DATA:
        doc = nlp.make_doc(text)
        example = Example.from_dict(doc, annotations)
        nlp.update([example], sgd=optimizer, losses=losses)
    
    print(f"Época {epoch+1} - Pérdida (Loss): {losses['textcat']:.4f}")

# 7. Probar el modelo con frases nuevas
frases_prueba = ["Uber al trabajo","Cena sandwich","Carga de gasolina", "Uber al dentista", "Viaje en autobús"]

print("\n--- Resultados de la clasificación ---")
for frase in frases_prueba:
    doc = nlp(frase)
    print(f"Frase: '{frase}' -> {doc.cats}")



"""
Script para el modelo de reconocimiento de entidades
"""

import spacy
from spacy.training import Example
import random

# 1. Crear un modelo vacío en español
nlp = spacy.blank("es")

# 2. Agregar el componente NER (Reconocimiento de Entidades)
ner = nlp.add_pipe("ner")

# 3. Registrar las etiquetas que queremos que el modelo aprenda
ner.add_label("CONCEPTO")
ner.add_label("MONTO")

# 4. Datos de entrenamiento (Frase, {"entities": [(inicio, fin, "ETIQUETA")]})
# NOTA: Debes contar exactamente los caracteres (el índice inicial y el final)
TRAIN_DATA = [
    (
        "almuerzo con amigos en restaurante 150 pesos",
        {"entities": [(0, 34, "CONCEPTO"), (35, 44, "MONTO")]}
    ),
    (
        "Cena hamburguesa con queso 200 pesos",
        {"entities": [(0, 26, "CONCEPTO"), (27, 36, "MONTO")]}
    ),
    (
        "Uber a casa 100 pesos",
        {"entities": [(0, 11, "CONCEPTO"), (12, 21, "MONTO")]}
    ),
    (
        "Pago de luz 4500 mxn",
        {"entities": [(0, 11, "CONCEPTO"), (12, 20, "MONTO")]}
    ),
    (
        "Desayuno sandwich con jamón 35 pesos",
        {"entities": [(0, 27, "CONCEPTO"), (28, 36, "MONTO")]}
    ),
    (
        "Pasaje de autobús 24",
        {"entities": [(0, 17,"CONCEPTO"), (18,19,"MONTO")]}
    ),
    (
        "Uber a casa 99",
        {"entities": [(0, 11,"CONCEPTO"), (12,13,"MONTO")]}
    )
]

# 5. Inicializar el entrenamiento del NER
optimizer = nlp.begin_training()

# 6. Bucle de entrenamiento
for epoch in range(30):
    random.shuffle(TRAIN_DATA)
    losses = {}
    
    for text, annotations in TRAIN_DATA:
        doc = nlp.make_doc(text)
        # Aquí se usa spacy.training.Example de la misma manera
        example = Example.from_dict(doc, annotations)
        nlp.update([example], sgd=optimizer, losses=losses)
        
    print(f"Época {epoch+1} - Pérdida (Loss): {losses['ner']:.4f}")

# 7. Probar el modelo entrenado con una frase nueva
frase_prueba = "Cena sushi con mi novia 400 pesos"
doc_resultado = nlp(frase_prueba)

print("\n--- Entidades Detectadas ---")
for ent in doc_resultado.ents:
    print(f"Texto: '{ent.text}' -> Etiqueta: {ent.label_}")
