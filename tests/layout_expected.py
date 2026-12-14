"""Target UUIDs keyed by question index, never used to build the model context."""
from source_fixture import fixed_id
def f(j):return fixed_id(f"recursive/1/{j}")
GOLD=["9856e635-03a5-45f6-97b9-63ec1a184d30","6f14a603-1ee3-4045-98a5-fa466b534b14",None,
      "45c90388-00e8-45b3-8f99-4004154cc8b3",f(2),f(3),f(14),f(21),None,f(97),f(66),None]
