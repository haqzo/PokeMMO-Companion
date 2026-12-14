"""Local-only fixture slice; neither a live Discord capture nor image permission."""
import copy
import json
from pathlib import Path

import pytest
from companion.phenomenon_protocol import encounter_state, validate_report
from relay.phenomena import normalize

BASE = json.loads((Path(__file__).parent / 'fixtures' / 'phenomena.json').read_text())['messages'][0]

@pytest.mark.parametrize('kind', ['Grass','Water','Dust','Shadow'])
def test_known_type_report_attribution(kind):
    message=copy.deepcopy(BASE)
    embed=message['embeds'][0]
    embed.update(title=f'{kind} Pheno at Pinwheel Forest (Inner)',description='No Pheno exclusives here',
                 footer={'text':'Published by Jamie | Data provided by Alphapedia'},
                 fields=[{'name':'Notes','value':'(Bottom Center)'},{'name':'HMs Required','value':'None required'}])
    report=normalize(message)
    assert report['type']==kind and report['location']=='Pinwheel Forest (Inner)'
    assert report['publisher']=='Jamie' and report['source']=='Alphapedia'
    assert report['notes']=='(Bottom Center)' and report['required_hms']=='None required'
    assert report['possible_pokemon'] is None
    assert encounter_state(report['description'],report['possible_pokemon'])=='none_reported'
    assert validate_report(report)==report

@pytest.mark.parametrize('footer',[None,{}, {'text':'Published by someone | Data provided by Another Source'}, {'text':'<@1234>'}])
def test_unknown_footer_is_not_attributed(footer):
    message=copy.deepcopy(BASE)
    message['embeds'][0]['footer']=footer
    assert normalize(message)['publisher'] is None

@pytest.mark.parametrize('description,possible,expected',[(None,None,'unknown'),('No Pheno exclusives here',None,'none_reported'),('No Pheno exclusives here',['Emolga'],'unknown'),('Possibly found here: Emolga',['Emolga'],'possible')])
def test_encounter_claims_are_bounded(description,possible,expected):
    assert encounter_state(description,possible)==expected
