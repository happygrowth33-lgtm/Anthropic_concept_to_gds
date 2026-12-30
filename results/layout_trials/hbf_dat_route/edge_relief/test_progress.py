"""Do not infer skipped iterations from gaps in the OpenROAD trace."""
from progress import rounds, skipped


def record(i,n):
    return (f'[INFO DRT-0195] Start {i}th optimization iteration.\n'
            f'[INFO DRT-0199]   Number of violations = {n}.\n'
            'Viol/Layer          M6\n'
            f'Short                {n}\n\n')


def test_explicit_skip():
    skip = '[INFO DRT-0200] Skipping iteration 26\n'
    data = record(25,34) + skip + record(27,8)
    assert skipped(data) == [26]
    assert list(rounds(data)) == [25,27]
    assert rounds(data)[27]['pass_number'] == 28
    for invalid in (data.replace(skip,''), data.replace(skip,skip+skip),data.replace(skip,record(26,8)+skip)):
        try:
            rounds(invalid)
        except AssertionError:
            continue
        raise AssertionError('Accepted undocumented or contradictory iteration')


if __name__=='__main__':
    test_explicit_skip()
