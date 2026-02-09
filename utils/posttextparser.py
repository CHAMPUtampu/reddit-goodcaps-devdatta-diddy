import os
import re
import time
from typing import List

# We'll try to use spacy if available, otherwise use a simple regex-based approach
try:
    import spacy
    SPACY_AVAILABLE = True
except ImportError:
    SPACY_AVAILABLE = False

from utils.console import print_step
from utils.voice import sanitize_text


# Simple sentence splitter using regex
def simple_sentence_splitter(text: str) -> List[str]:
    # Split on common sentence terminators
    sentences = re.split(r'(?<=[.!?])\s+', text)
    # Filter out empty sentences
    return [sent.strip() for sent in sentences if sent.strip()]


# working good
def posttextparser(obj, *, tried: bool = False) -> List[str]:
    text: str = re.sub("\n", " ", obj)
    
    if SPACY_AVAILABLE:
        try:
            nlp = spacy.load("en_core_web_sm")
            doc = nlp(text)
            newtext = []
            for line in doc.sents:
                if sanitize_text(line.text):
                    newtext.append(line.text)
            return newtext
        except OSError as e:
            if not tried:
                try:
                    os.system("python -m spacy download en_core_web_sm")
                    time.sleep(5)
                    return posttextparser(obj, tried=True)
                except Exception:
                    print_step("Failed to download spacy model. Using simple sentence splitter instead.")
                    return simple_sentence_splitter(text)
            print_step(
                "The spacy model can't load. Using simple sentence splitter instead."
            )
            return simple_sentence_splitter(text)
    else:
        print_step("Spacy not available. Using simple sentence splitter instead.")
        return simple_sentence_splitter(text)
