import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent

load_dotenv(ROOT / ".env")

GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")
GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")
GROQ_BASE_URL = "https://api.groq.com/openai/v1"

KB_DIR = ROOT / "knowledge_base"
INDEX_DIR = KB_DIR / "index"
INDEX_FILE = INDEX_DIR / "kb.faiss"
CHUNKS_FILE = INDEX_DIR / "chunks.json"
DATA_DIR = ROOT / "data"
OUTPUT_DIR = ROOT / "outputs"

EMBED_MODEL = "all-MiniLM-L6-v2"
TOP_K = 5
MIN_SCORE = 0.30

WORK_START_HOUR = 5        
WORK_END_HOUR = 19         
SHIFT_HOURS = 8            
BAN_START = (6, 15)        
BAN_END = (9, 15)          
BAN_HOURS = (12, 13, 14)   
SUN_START, SUN_END = 7, 17 
MAX_REVISIONS = 3          
