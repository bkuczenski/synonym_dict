from synonym_dict.tests.test_synonym_dict import TestContainer
from .compartment import Compartment, InvalidSubCompartment
from .compartment_manager import CompartmentManager, NonSpecificCompartment, InconsistentLineage
import copy
import json
import os
import tempfile
import unittest


class CompartmentContainer(object):
    class CompartmentTest(unittest.TestCase):

        def test_parent(self):
            c = Compartment('emissions')
            d = Compartment('emissions to air', parent=c)
            e = Compartment('emissions to urban air', parent=d)
            f = Compartment('emissions to rural air', 'emissions from high stacks', parent=d)
            self.assertSetEqual(set(i for i in d.subcompartments), {e, f})
            self.assertListEqual([str(k) for k in c.self_and_subcompartments], ['emissions', 'emissions to air',
                                                                                'emissions to rural air',
                                                                                'emissions to urban air'])

        def test_seq(self):
            c = Compartment('emissions')
            d = Compartment('emissions to air', parent=c)
            e = Compartment('emissions to urban air', parent=d)
            self.assertListEqual(e.seq, [c, d, e])

        def test_serialize(self):
            c = Compartment('emissions')
            d = Compartment('emissions to air', parent=c)
            j = d.serialize()
            self.assertEqual(j['name'], 'emissions to air')
            self.assertSetEqual(set(j.keys()), {'name', 'synonyms', 'parent'})

        def test_serialize_top_level(self):
            c = Compartment('emissions')
            self.assertDictEqual(c.serialize(), {'name': 'emissions'})

            c_syn = Compartment('emissions', 'emission', 'EM')
            self.assertDictEqual(c_syn.serialize(), {
                'name': 'emissions',
                'synonyms': ['EM', 'emission']
            })

        def test_serialize_subcompartment(self):
            c = Compartment('emissions')
            d = Compartment('emissions to air', 'air', 'atmosphere', parent=c)
            j = d.serialize()
            self.assertEqual(j['name'], 'emissions to air')
            self.assertEqual(j['parent'], 'emissions')
            self.assertListEqual(j['synonyms'], ['air', 'atmosphere', 'emissions; emissions to air'])
            self.assertNotIn('emissions to air', j['synonyms'])

        def test_serialize_flattens_child(self):
            c = Compartment('emissions')
            d = Compartment('emissions to air', 'air', parent=c)
            child = Compartment('to air', 'atmosphere', 'air')
            d.add_child(child)
            j = d.serialize()
            self.assertEqual(j['name'], 'emissions to air')
            self.assertEqual(j['parent'], 'emissions')
            self.assertListEqual(j['synonyms'], ['air', 'atmosphere', 'emissions; emissions to air', 'to air'])

        def test_iter(self):
            c = Compartment('emissions')
            d = Compartment('emissions to air', parent=c)
            e = Compartment('emissions to urban air', parent=d)
            self.assertListEqual(e.as_list(), ['emissions', 'emissions to air', 'emissions to urban air'])
            self.assertTupleEqual(tuple(e), ('emissions', 'emissions to air', 'emissions to urban air'))

    class CompartmentManagerTest(TestContainer.SynonymDictTest):
        """
        What do we want compartment managers to do?

         - one, keep track of compartments that are encountered
          = add them (hierarchicaly)
          = add synonyms as appropriate
         - two, retrieve a compartment from a string (the syndict already handles this)
         - three, that's really it.  managing a set of canonical compartments is a separate task.
        """
        def _test_class(self, ignore_case=True):
            if ignore_case is False:
                self.skipTest('skipping case sensitive test')
            else:
                return CompartmentManager()

        def test_add_object(self):
            with self.assertRaises(TypeError):
                super(CompartmentContainer.CompartmentManagerTest, self).test_add_object()

        def setUp(self):
            self.cm = CompartmentManager()
            #

        def _add_water_dict(self):
            self.cm.new_entry('Emissions')
            d = {'name': 'water emissions',
                 'synonyms': [
                     'emissions to water',
                     'emissions to surface water',
                     'water'
                 ],
                 'parent': 'emissions'}
            self.cm._add_from_dict(d)

        def test_add_from_dict(self):
            self._add_water_dict()
            self.assertEqual(str(self.cm['water']), 'water emissions')

        def test_add_none_parent(self):
            self.cm.load_dict({'Compartments': [
                {'name': 'A non-emission',
                 'synonyms': ['an un-emission'],
                 'parent': None}]})
            self.assertEqual(self.cm['A non-emission'].parent, None)

        def test_detect_missing_parent(self):
            with self.assertRaises(KeyError):
                self.cm.load_dict({'Compartments': [
                    {'name': 'A non-emission',
                     'synonyms': ['an un-emission'],
                     'parent': 'none'}]})

        def test_0_add_hier(self):
            self.cm.add_compartments(['emissions', 'emissions to air', 'emissions to urban air'])
            self.assertIs(self.cm['emissions to air'], self.cm['emissions to urban air'].parent)

        def test_strip_name(self):
            c = self.cm.add_compartments(['NETL Elementary Flows', ' [Resources] '])
            self.assertEqual(c.name, '[Resources]')

        def test_idempotent(self):
            """
            getting a context should return the context
            :return:
            """
            ca = self.cm.new_entry('Resources')
            cx = self.cm['resources']
            self.assertIs(self.cm[cx], cx, ca)

        '''
        def test_null(self):
            cx = self.cm[None]
            self.assertIs(cx, self.cm._null_entry)
        '''

        def test_add_null(self):
            cx = self.cm.add_compartments(())
            self.assertIs(cx, self.cm._null_entry)

        def test_retrieve_null(self):
            cx = self.cm[()]
            self.assertIs(cx, self.cm._null_entry)

        def test_toplevel(self):
            self.cm.add_compartments(['social hotspots', 'labor', 'child labor'])
            self.assertIn('social hotspots', (str(x) for x in self.cm.top_level_compartments))

        def test_unspecified(self):
            c = self.cm.add_compartments(['emissions', 'water', 'unspecified'])
            self.assertEqual(c.name, 'water')
            self.assertEqual(self.cm['water, unspecified'].name, 'water')

        def test_parentage(self):
            c = self.cm.add_compartments(['street', 'address', 'room'])
            with self.assertRaises(InvalidSubCompartment):
                c.top().parent = c

        def test_top_level_nonspecific(self):
            with self.assertRaises(NonSpecificCompartment):
                self.cm.add_compartments(['unspecified', 'unspecified water'])

        def test_retrieve_nonspecific(self):
            with self.assertRaises(NonSpecificCompartment):
                self.cm.__getitem__('undefined')
            with self.assertRaises(NonSpecificCompartment):
                self.cm.__getitem__(None)

        def test_retrieve_nonspecific_typed(self):
            f0 = self.cm.add_compartments(('forble',))
            c0 = self.cm._syn_type('forble')
            c1 = self.cm._syn_type('unspecified', parent=c0)
            self.assertIs(self.cm[c1], f0)
            f1 = self.cm.new_entry('unspecified', parent=f0)
            self.assertIs(self.cm[c1], f1)

        def test_count_of_items(self):
            self._add_water_dict()
            self.assertEqual(len(self.cm), len(list(self.cm.objects)))

        _water_dict_objects = 2

        def test_no_lingering_subcompartments(self):
            self._add_water_dict()
            self.assertEqual(len(list(self.cm.objects)), self._water_dict_objects)
            p = self.cm['water emissions']
            k = self.cm.new_entry('zerbet', parent=p)
            self.assertEqual(len(list(self.cm.objects)), self._water_dict_objects + 1)
            k2 = self.cm.new_entry('zerbet', parent=p)
            self.assertEqual(len(list(self.cm.objects)), self._water_dict_objects + 1)
            self.assertIs(k, k2)

        def test_skip_nonspecific_spec(self):
            ew = self.cm.add_compartments(['household items', 'furniture'])
            dw = self.cm.add_compartments(['furniture', 'unspecified', 'droll'])
            self.assertIs(dw.parent, ew)
            fw = self.cm.add_compartments(['furniture', 'unspecified', 'serious'])
            self.assertIs(dw.parent, fw.parent)
            self.assertIs(self.cm['furniture, unspecified'], ew)
            with self.assertRaises(NonSpecificCompartment):
                self.cm.__getitem__('unspecified')

        def test_retrieve_by_tuple(self):
            self._add_water_dict()
            w = self.cm['water']
            self.assertIs(w, self.cm[('emissions', 'water emissions')])

        def test_retrieve_tuple_by_synonym(self):
            res = self.cm.new_entry('Resources')
            ing = self.cm.new_entry('from ground', 'in ground', parent=res)
            self.assertIs(self.cm['in ground'].name, 'from ground')
            self.assertIs(self.cm['Resources', 'in ground'], ing)

        def test_cross_lineage(self):
            self.cm.add_compartments(['emissions', 'to water', 'freshwater'])
            self.cm.add_compartments(['emissions', 'to air', 'indoor'])
            with self.assertRaises(KeyError):
                self.cm.__getitem__(('emissions', 'to air', 'freshwater'))

        def test_distinct_lineage(self):
            fc = self.cm.add_compartments(['fuels', 'coal', 'bituminous'])
            with self.assertRaises(InconsistentLineage):
                self.cm.add_compartments(['heat', 'coal', 'pulverized'])
            hc = self.cm.add_compartments(['heat', 'coal', 'pulverized'], conflict='rename')
            self.assertIs(fc.parent, self.cm['fuels', 'coal'])
            self.assertIs(hc.parent, self.cm['heat', 'coal'])
            self.assertIs(fc, self.cm['coal', 'bituminous'])
            with self.assertRaises(KeyError):
                ''' # this doesn't work because the user's specification is ambiguous in conflicting ways. 
                There is no way for the manager to know that 'coal' is an acceptable way to refer to 'heat, coal'
                because at the time 'heat', 'coal' was disclosed to it, 'coal' already had a meaning. user authorized
                rename and must use the context returned by the manager.
                if the user had just specified 'pulverized' the request would not be ambiguous
                '''
                self.assertIs(hc, self.cm['coal', 'pulverized'])

        def test_retrieve_tuple_unspecified(self):
            o = self.cm.new_entry('to air')
            a = self.cm['to air']
            self.assertIs(o, a)
            self.assertIs(a, self.cm['to air', 'unspecified'])
            b = self.cm.add_compartments(('Emissions', 'to air', 'unspecified'))
            self.assertIs(b, a)
            self.assertIs(a, self.cm['to air, unspecified'])

        '''
        Potential Glitch cases:
         * relative add
         * omitted descendant -> should not be valid (e.g. troposphere/urban/ground-level vs troposphere/ground-level)
         * conflict in specified parent -> InconsistentLineage
         * omitted head, i.e. relative add -> should be valid
        '''
        def test_relative_add(self):
            self._add_water_dict()
            uw = self.cm['water']
            ud = self.cm.add_compartments(['water', 'lake water'])
            self.assertIs(uw, ud.parent)
            self.assertListEqual(ud.as_list(), ['Emissions', 'water emissions', 'lake water'])

        def test_omitted_descendant(self):
            # changed in 0.2.6
            self.cm.add_compartments(['emissions', 'to air', 'to urban air'])  # confirm that this exists
            with self.assertRaises(InconsistentLineage):
                self.cm.add_compartments(['emissions', 'to urban air', 'to urban center'])

        def test_omitted_head(self):
            # added in 0.2.6
            ua = self.cm.add_compartments(['emissions', 'to air', 'to urban air'])  # confirm that this exists
            uc = self.cm.add_compartments(['to urban air', 'to urban center'])
            self.assertIs(uc.parent, ua)

        def test_inconsistent_lineage(self):
            """
            The exception here is because 'water' is a synonym to 'emissions from water' which conflicts with
            'resources'
            :return:
            """
            self._add_water_dict()
            with self.assertRaises(InconsistentLineage):
                self.cm.add_compartments(['resources', 'water'], conflict=None)

        def test_inconsistent_lineage_match(self):
            """
            When an intermediate descendant conflicts, we can either raise the exception (cautious) or do some clever
            regex-based predictive guessing (reckless)
            :return:
            """
            self._add_water_dict()
            rw = self.cm.add_compartments(['resources', 'from water'])
            fw = self.cm.add_compartments(['resources', 'water', 'fresh water'], conflict='match')

            self.assertIs(fw.parent, rw)

        def test_inconsistent_lineage_skip(self):
            """
            When an intermediate descendant conflicts, we can either raise the exception (cautious) or do some clever
            regex-based predictive guessing (reckless)
            :return:
            """
            self._add_water_dict()
            rw = self.cm.add_compartments(['resources', 'from water'])
            fw = self.cm.add_compartments(['resources', 'water', 'fresh water'], conflict='skip')

            self.assertIs(fw.parent, rw.parent)

        def test_inconsistent_lineage_rename(self):
            """
            If we get an inconsistent lineage error on a subcompartment, this is caused by a synonym collision. We can solve
            it by renaming the new subcompartment to be based on its parent, which must be non-conflicting.

            For rename we use a comma-separated join so that semicolon remains the operative parent-child separator
            :return:
            """
            self._add_water_dict()
            self.cm.new_entry('Resources')
            rw = self.cm.add_compartments(['resources', 'water'], conflict='rename')
            self.assertIs(rw.parent, self.cm['resources'])
            self.assertEqual(rw.name, 'Resources, water')

        def test_ambiguous_lineage(self):
            self.cm.new_entry('Emissions', 'emission')
            aq = self.cm.add_compartments(['emission', 'to water', 'subterranean', 'fresh water body', 'aquifer'])
            rv = self.cm.add_compartments(['emission', 'to water', 'fresh water body', 'river'], conflict='rename')
            self.assertIs(self.cm['fresh water body'], aq.parent)
            self.assertIs(self.cm['to water, fresh water body'], rv.parent)
            with self.assertRaises(KeyError):
                self.cm.__getitem__(('Emissions', 'to water', 'fresh water body', 'aquifer'))
            self.assertIs(self.cm.__getitem__(('Emissions', 'to water', 'subterranean', 'fresh water body', 'aquifer')),
                          aq)
            self.assertIs(self.cm.__getitem__(('Emissions', 'to water', 'fresh water body', 'river')),
                          rv)

        def test_as_list(self):
            r_l = ['elementary flows', 'resources', 'water', 'subterranean']
            e_l = ['elementary flows', 'emissions', 'water', 'subterranean']
            r = self.cm.add_compartments(r_l)
            e = self.cm.add_compartments(e_l, conflict='rename')
            self.assertEqual(r.name, 'subterranean')
            self.assertEqual(e.name, 'emissions, water, subterranean')
            self.assertListEqual(r.as_list(), r_l)
            self.assertListEqual(e.as_list(), e_l)

        def _build_sample_hierarchy(self):
            cm = CompartmentManager()
            e = cm.new_entry('emissions', 'emission')
            air = cm.new_entry('emissions to air', 'air', parent=e)
            cm.new_entry('emissions to urban air', 'urban air', parent=air)
            cm.new_entry('emissions to rural air', 'rural air', 'high stacks', parent=air)
            res = cm.new_entry('resources', 'resource')
            cm.new_entry('in ground', 'from ground', parent=res)
            return cm

        def _assert_managers_equivalent(self, cm1, cm2):
            self.assertEqual(len(cm2), len(cm1))
            objs1 = list(cm1.objects)
            objs2 = list(cm2.objects)
            self.assertEqual(len(objs2), len(cm2))
            self.assertListEqual([c.name for c in objs2], [c.name for c in objs1])
            for c1 in objs1:
                c2 = cm2[c1.name]
                self.assertEqual(c2.name, c1.name)
                self.assertEqual(None if c2.parent is None else c2.parent.name,
                                 None if c1.parent is None else c1.parent.name)
                self.assertSetEqual({s.name for s in c2.subcompartments},
                                    {s.name for s in c1.subcompartments})
                self.assertListEqual([s.name for s in c2.seq], [s.name for s in c1.seq])
                self.assertListEqual(c2.as_list(), c1.as_list())
                for term in c1.terms:
                    self.assertIs(cm2[term], c2)
                    self.assertIs(cm2[term.upper()], c2)

        def test_serialize_deserialize_roundtrip(self):
            cm1 = self._build_sample_hierarchy()
            data = cm1.serialize()
            cm2 = CompartmentManager()
            cm2.load_dict(data)
            self._assert_managers_equivalent(cm1, cm2)
            self.assertEqual(cm2.serialize(), data)
            for c1 in cm1.objects:
                self.assertSetEqual(set(cm2.synonyms(c1.name)), set(cm1.synonyms(c1)))
            self.assertIs(cm2[('emissions', 'emissions to air', 'emissions to urban air')],
                          cm2['urban air'])
            self.assertIs(cm2[('emissions', 'air', 'high stacks')],
                          cm2['emissions to rural air'])
            self.assertIs(cm2[('RESOURCES', 'FROM GROUND')], cm2['in ground'])

        def test_load_dict_out_of_order(self):
            cm1 = self._build_sample_hierarchy()
            data = cm1.serialize()
            scrambled = {'Compartments': list(reversed(data['Compartments']))}
            cm2 = CompartmentManager()
            cm2.load_dict(scrambled)
            self._assert_managers_equivalent(cm1, cm2)
            self.assertEqual(cm2.serialize(), data)

        def test_load_dict_parent_by_synonym(self):
            data = {
                'Compartments': [
                    {'name': 'urban', 'parent': 'to air'},
                    {'name': 'air', 'synonyms': ['to air', 'atmosphere'], 'parent': 'EMISSION'},
                    {'name': 'Emissions', 'synonyms': ['emission']}
                ]
            }
            self.cm.load_dict(data)
            self.assertIs(self.cm['air'].parent, self.cm['Emissions'])
            self.assertIs(self.cm['urban'].parent, self.cm['air'])
            self.assertListEqual(self.cm['urban'].as_list(), ['Emissions', 'air', 'urban'])
            self.assertIs(self.cm[('emission', 'atmosphere', 'urban')], self.cm['urban'])

        def test_load_dict_cyclic_parent(self):
            with self.assertRaises(KeyError):
                self.cm.load_dict({'Compartments': [
                    {'name': 'A', 'parent': 'B'},
                    {'name': 'B', 'parent': 'A'}
                ]})
            with self.assertRaises(KeyError):
                self.cm.load_dict({'Compartments': [
                    {'name': 'self_ref', 'parent': 'self_ref'}
                ]})

        def test_load_dict_deep_reversed_hierarchy(self):
            depth = 55
            entries = [{'name': 'level_%d' % i, 'parent': 'level_%d' % (i - 1)}
                       for i in range(depth, 1, -1)]
            entries.append({'name': 'level_1'})
            self.cm.load_dict({'Compartments': entries})
            self.assertEqual(len(self.cm), depth)
            self.assertEqual(len(self.cm['level_%d' % depth].seq), depth)

        def test_load_dict_does_not_mutate_input(self):
            cm1 = self._build_sample_hierarchy()
            data = cm1.serialize()
            snapshot = copy.deepcopy(data)

            cm2 = CompartmentManager()
            cm2.load_dict(data)
            self.assertEqual(data, snapshot)

            cm3 = CompartmentManager()
            cm3.load_dict(data)
            self.assertEqual(data, snapshot)
            self._assert_managers_equivalent(cm1, cm2)
            self._assert_managers_equivalent(cm1, cm3)

        def test_save_and_load_file_roundtrip(self):
            cm1 = self._build_sample_hierarchy()
            with tempfile.TemporaryDirectory() as tmpdir:
                fn = os.path.join(tmpdir, 'compartments.json')
                cm1.save(fn)
                with open(fn, 'r') as fp:
                    raw = json.load(fp)
                self.assertEqual(raw, cm1.serialize())

                cm2 = CompartmentManager(source_file=fn)
                self._assert_managers_equivalent(cm1, cm2)
                self.assertEqual(cm2.serialize(), cm1.serialize())

                cm2.add_compartments(['emissions', 'emissions to air', 'indoor air'])
                cm2.save()

                cm3 = CompartmentManager()
                cm3.load(fn)
                self._assert_managers_equivalent(cm2, cm3)
                self.assertIs(cm3[('emissions', 'emissions to air', 'indoor air')], cm3['indoor air'])

        def test_serialize_deserialize_rename_and_nonspecific(self):
            cm1 = CompartmentManager()
            r_l = ['elementary flows', 'resources', 'water', 'subterranean']
            e_l = ['elementary flows', 'emissions', 'water', 'subterranean']
            cm1.add_compartments(['elementary flows', 'resources', 'water', 'unspecified'])
            cm1.add_compartments(['elementary flows', 'emissions', 'water', 'unspecified'], conflict='rename')
            cm1.add_compartments(r_l)
            cm1.add_compartments(e_l, conflict='rename')
            cm1.add_compartments(['household items', 'furniture'])
            cm1.add_compartments(['furniture', 'unspecified', 'droll'])

            data = cm1.serialize()
            snapshot = copy.deepcopy(data)

            cm2 = CompartmentManager()
            cm2.load_dict(data)
            self.assertEqual(data, snapshot)
            self._assert_managers_equivalent(cm1, cm2)
            self.assertEqual(cm2.serialize(), snapshot)

            self.assertEqual(cm2[tuple(r_l)].name, 'subterranean')
            self.assertEqual(cm2[tuple(e_l)].name, 'emissions, water, subterranean')
            self.assertListEqual(cm2[tuple(r_l)].as_list(), r_l)
            self.assertListEqual(cm2[tuple(e_l)].as_list(), e_l)
            self.assertIs(cm2['water, unspecified'], cm2['water'])
            self.assertIs(cm2[('elementary flows', 'resources', 'water', 'unspecified')],
                          cm2['water'])
            self.assertIs(cm2['emissions, water, unspecified'], cm2['emissions, water'])
            self.assertIs(cm2[('elementary flows', 'emissions', 'water', 'unspecified')],
                          cm2['emissions, water'])
            self.assertIs(cm2['furniture, unspecified'], cm2['furniture'])
            self.assertIs(cm2[('furniture', 'unspecified', 'droll')], cm2['droll'])

        def test_failed_and_pruned_new_entry_does_not_leak_subcompartments(self):
            e = self.cm.new_entry('emissions')
            self.cm.new_entry('resources')
            w = self.cm.new_entry('water', parent=e)
            with self.assertRaises(InconsistentLineage):
                self.cm.load_dict({'Compartments': [
                    {'name': 'water', 'parent': 'resources'}
                ]})
            self.assertEqual(len(self.cm), 3)
            self.assertEqual(len(list(self.cm.objects)), 3)
            self.assertListEqual(list(self.cm['resources'].subcompartments), [])

            # Fully pruned duplicate under the same parent (with or without create_child)
            # must not leave an unregistered ghost node in parent.subcompartments
            pruned = self.cm.new_entry('water', parent=e, prune=True)
            self.assertIs(pruned, w)
            self.assertEqual(len(list(e.subcompartments)), 1)

            pruned_child = self.cm.new_entry('water', parent=e, prune=True, create_child=True)
            self.assertIs(pruned_child, w)
            self.assertEqual(len(list(e.subcompartments)), 1)
            self.assertEqual(len(self.cm), 3)
            self.assertEqual(len(list(self.cm.objects)), 3)

            # Serialized state must reload cleanly
            cm2 = CompartmentManager()
            cm2.load_dict(self.cm.serialize())
            self._assert_managers_equivalent(self.cm, cm2)


class CompartmentTest(CompartmentContainer.CompartmentTest):
    pass


class CompartmentManagerTest(CompartmentContainer.CompartmentManagerTest):
    pass


if __name__ == '__main__':
    unittest.main()
