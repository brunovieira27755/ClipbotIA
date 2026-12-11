import re
import unicodedata

def norm(s):
    s=unicodedata.normalize('NFKD',str(s or '').casefold())
    return ''.join(c for c in s if not unicodedata.combining(c))


def match(pat,txt):return bool(re.search(pat,norm(txt)))


def signals(text):
    s=norm(text).strip()
    return {
        'question': bool(re.search(r'\?\s*$|\b(?:por que|porque voce|como assim|qual|quando|quanto|quem|onde|sera que|voce acha|o que aconteceu|como foi)\b',s)),
        'answer': bool(re.search(r'\b(?:porque|por isso|pois|na verdade|sim|nao|claro|a resposta|aconteceu|foi assim|entao)\b',s)),
        'setup': bool(re.search(r'\b(?:vou|vamos|preciso|tentar|desafio|objetivo|duvido|impossivel|prometi|se eu|quando eu|a ideia|imagina)\b',s)),
        'turn': bool(re.search(r'\b(?:mas|so que|porem|de repente|entretanto|ate que|no entanto|do nada)\b',s)),
        'outcome': bool(re.search(r'\b(?:consegui|conseguimos|deu certo|resultado|finalmente|aconteceu|ganhou|perdeu|resolveu|terminou|acabou|funcionou|deu errado)\b',s)),
        'reaction': bool(re.search(r'\b(?:caraca|nossa|meu deus|nao acredito|que isso|kkkk+|hahaha+|serio|olha isso)\b',s)),
        'conclusion': bool(re.search(r'\b(?:portanto|resumindo|em resumo|concluindo|no fim|no final|por isso|foi assim|a conclusao)\b',s)),
        'topic_change': bool(re.search(r'^\s*(?:(?:agora|entao|bom|bem)\s+)?(?:mudando de assunto|outro assunto|sobre outra coisa|falando de outra coisa|proximo assunto)\b',s)),
        'dangling': bool(re.search(r'\b(?:mas|porque|pois|que|e|entao|se|quando|para|sobre)\s*[,.…:;!?]*$',s)),
        'weak_start': bool(re.search(r'^\s*(?:isso|esse|essa|ele|ela|eles|elas|ai|entao|mas|porque|por isso|e|tambem)\b',s)),
    }


