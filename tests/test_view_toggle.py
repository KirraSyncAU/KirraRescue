import pathlib,unittest
S=(pathlib.Path(__file__).parent.parent/"app.py").read_text()
class ViewToggle(unittest.TestCase):
 def test_header_toggle_cards_default(self):
  self.assertIn("id=viewsel",S);self.assertIn('value=cards>▦ Cards',S);self.assertIn('value=list>☰ List',S)
  self.assertIn("onchange=\"setView(this.value)\"",S)
 def test_persisted_default_cards(self):
  self.assertIn("localStorage.setItem('kirra-view',v)",S)
  self.assertIn("localStorage.getItem('kirra-view')||'cards'",S)
  self.assertIn("document.body.dataset.view=v",S)
 def test_list_compact_all_sections(self):
  for sel in ["body[data-view=list] .grid","body[data-view=list] .togglegrid",
              "body[data-view=list] .filegrid","body[data-view=list] .gauges",
              "body[data-view=list] .togglecard","body[data-view=list] .diskcard",
              "body[data-view=list] .card"]:
   self.assertIn(sel,S)
 def test_card_style_present(self):
  self.assertIn(".togglegrid{display:grid",S);self.assertIn(".togglecard{",S)
  self.assertIn(".togglecard:has(input:checked)",S)
if __name__=="__main__": unittest.main()
