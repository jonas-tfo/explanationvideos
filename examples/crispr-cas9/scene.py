"""CRISPR-Cas9 episode: Manim scene with Blender-rendered PDB structures.

Hand-written reference scene for the asset pipeline: every molecule on screen
is a real deposited structure (5F9R, 4ZT0, 1BNA) rendered headless in Blender
and composited as a tracked clip, and everything schematic is built from
`explainer.bio`.
"""

from manim import *

from explainer.bio import (PALETTE, BaseTile, CRISPRArray, Duplex, Strand,
                           burst, chip, complement, glow, thread)
from explainer.clips import PlayClip
from explainer.scene import ExplainerScene

config.background_color = PALETTE["bg"]

INK = PALETTE["ink"]
MUTED = PALETTE["muted"]
ACCENT = PALETTE["accent"]


def body(text, size=30, color=INK, width=11.0):
    t = Text(text, font_size=size, color=color)
    if t.width > width:
        t.scale_to_fit_width(width)
    return t


def stat(value, caption, color=ACCENT, value_size=76, cap_size=24):
    v = Text(value, font_size=value_size, weight="BOLD", color=color)
    c = Text(caption, font_size=cap_size, color=MUTED)
    return VGroup(v, c).arrange(DOWN, buff=0.22)


def scissors(color=PALETTE["highlight"], size=0.5):
    """A cut marker: two crossed blades over a gap."""
    a = Line(LEFT * size * 0.5 + DOWN * size * 0.5, RIGHT * size * 0.5 + UP * size * 0.5,
             stroke_width=5, color=color)
    b = Line(LEFT * size * 0.5 + UP * size * 0.5, RIGHT * size * 0.5 + DOWN * size * 0.5,
             stroke_width=5, color=color)
    return VGroup(a, b)


class Explainer(ExplainerScene):
    voice = "Hugh"
    accent = ACCENT

    def construct(self):
        self.backdrop()
        self.intro()
        self.bacterial_memory()
        self.finding_the_site()
        self.the_lock_turns()
        self.two_blades()
        self.the_repair()
        self.limits()
        self.outro()

    # ------------------------------------------------------------------ 1
    def intro(self):
        self.chapter("Introduction")
        year = Text("1987", font_size=110, weight="BOLD", color=ACCENT).set_opacity(0.95)
        where = Text("Osaka", font_size=28, color=MUTED).next_to(year, DOWN, buff=0.25)
        opening = VGroup(year, where).move_to(ORIGIN)

        gene = RoundedRectangle(width=4.2, height=0.6, corner_radius=0.12)
        gene.set_fill(PALETTE["panel"], 1).set_stroke(MUTED, 2)
        gene_label = Text("iap gene", font_size=22, color=INK).move_to(gene)
        tail = CRISPRArray(5, spacer_w=0.7).scale(0.95)
        strip = VGroup(gene, tail).arrange(RIGHT, buff=0.3)
        strip.scale_to_fit_width(12.4).move_to(ORIGIN)
        gene_label.move_to(gene)

        with self.voiceover("In 1987, a team in Osaka sequenced a bacterial gene, ran past the end of it, and found something they could not explain. Twenty-nine letters of DNA, repeated five times, with unrelated stretches wedged between the copies. They wrote a single puzzled sentence about it and moved on. That accident became the most precise tool biology has for rewriting a genome. Not because anyone set out to build one, but because bacteria had already solved the hardest part.") as beat:
            self.sfx("tick")
            self.play(FadeIn(year, shift=UP * 0.3), run_time=1.0)
            self.play(FadeIn(where), run_time=0.6)
            self.play(opening.animate.scale(0.42).to_corner(UL, buff=0.5), run_time=0.9)
            self.cite("Ishino et al., 1987")
            self.sfx("whoosh")
            self.play(GrowFromEdge(gene, LEFT), FadeIn(gene_label), run_time=1.4)
            self.play(LaggedStart(*[GrowFromCenter(u) for u in tail.units],
                                  lag_ratio=0.12), run_time=2.6)
            rep = chip("29 letters, five times", "#c9ced8", font_size=22)
            rep.next_to(tail, UP, buff=0.45)
            spa = chip("something else in between", PALETTE["virus"], font_size=22)
            spa.next_to(tail, DOWN, buff=0.45)
            self.play(FadeIn(rep, shift=DOWN * 0.15),
                      *[Indicate(u, color="#ffffff", scale_factor=1.15)
                        for u in tail.units[0::2]], run_time=1.6)
            self.play(FadeIn(spa, shift=UP * 0.15),
                      *[Indicate(u, scale_factor=1.15) for u in tail.spacers], run_time=1.6)
            self.wait(1.2)
            self.clear_citation()
            self.play(FadeOut(VGroup(rep, spa, strip, gene_label, opening)), run_time=0.8)

            hero = self.molecule("cas9_hero", height=5.6).shift(DOWN * 0.35)
            title = Text("How CRISPR Actually Finds One Site in a Genome", font_size=40, weight="BOLD", color="#ffffff")
            title.scale_to_fit_width(min(title.width, 11.8)).to_edge(UP, buff=0.5)
            hero.start_turning(rate=0.5)
            self.sfx("chime")
            self.play(FadeIn(hero, scale=1.04), run_time=1.6)
            self.play(Write(title), run_time=1.4)
            self.wait(max(1.0, beat.duration - (self.now - beat.start) - 0.4))
        hero.stop_turning()
        self.play(FadeOut(hero), FadeOut(title), run_time=0.7)

    # ------------------------------------------------------------------ 2
    def bacterial_memory(self):
        header = self.section_card(1, "A Bacterial Memory", "an immune system with no cells")
        self.cite("Mojica et al., 2005")

        # The cell and the virion are modelled and lit in Blender rather than
        # drawn: a capsule with a circular chromosome and helical flagella reads
        # as an organism, where an outline with lines coming off it does not.
        cell = self.molecule("bacterium_cell", width=6.4).shift(UP * 0.55 + LEFT * 1.1)
        phage = self.molecule("phage_particle", height=2.4)
        phage.move_to([3.4, 2.5, 0])          # fixed spot: clear of the cell, inside frame
        array = CRISPRArray(3, spacer_w=0.7, h=0.36).scale(0.9)
        array.next_to(cell, DOWN, buff=0.5)

        with self.voiceover("For eighteen years, nobody knew what the repeats were for. Then Francisco Mojica, working in Alicante, lined up the spacers, the unique stretches sitting between the repeats, against every sequence database he could reach. They matched viruses. Specifically, they matched bacteriophages, the viruses that infect bacteria. The repeat array was a filing cabinet of past infections, and Mojica proposed that it was an immune system written into the genome. In 2007, a group at a yoghurt company tested that idea directly. They took Streptococcus thermophilus, the bacterium that ferments yoghurt, and attacked it with phage. The bacteria that survived had new spacers in their arrays, copied from the virus that had just failed to kill them. Delete a spacer, and resistance to that one phage disappeared. Add a spacer, and resistance appeared. That is memory, specificity, and inheritance, which is most of what an immune system is, in an organism with no immune cells. The mechanism is the part that matters for everything that follows. The bacterium transcribes its spacers into short RNA molecules. Each one is a guide. The guide is handed to a protein, and the protein carries it around the cell like a wanted poster. When the same virus comes back, the guide finds the matching sequence in the viral DNA, and the protein cuts it.") as beat:
            cell.start_turning(rate=0.5)       # keeps turning under everything else
            self.play(FadeIn(cell), run_time=1.2)
            self.pace(beat, 0.06)
            self.sfx("pop")
            self.play(FadeIn(array, shift=UP * 0.2), run_time=1.0)
            label = chip("CRISPR array", "#c9ced8", font_size=20)
            label.next_to(array, LEFT, buff=0.4)
            self.play(FadeIn(label), run_time=0.6)
            self.pace(beat, 0.14)

            spacer_tags = VGroup()
            for i, sp in enumerate(array.spacers):
                tag = Text("phage DNA", font_size=16, color=sp.get_color())
                tag.next_to(sp, UP, buff=1.0 + 0.0 * i)
                spacer_tags.add(tag)
            match = chip("these match viruses", PALETTE["virus"], font_size=22)
            match.next_to(array, DOWN, buff=0.45)
            self.play(FadeIn(match, shift=DOWN * 0.2),
                      *[Flash(sp, color=sp.get_color(), line_length=0.18) for sp in array.spacers],
                      run_time=1.8)
            self.pace(beat, 0.27)
            self.play(FadeOut(match), run_time=0.5)

            self.clear_citation()
            self.cite("Barrangou et al., 2007")
            phage.start_turning(rate=0.5)
            self.sfx("whoosh")
            self.play(FadeIn(phage, shift=UP * 0.4), run_time=1.0)
            self.pace(beat, 0.34)

            # land on the cell, tail fibres down on the membrane
            contact = cell.edge_of("body", UP) + RIGHT * 0.6
            self.sfx("thud")
            self.play(phage.animate.move_to(contact + UP * (phage.height / 2 - 0.25)),
                      run_time=1.1)
            phage.stop_turning()
            self.pace(beat, 0.39)

            # the genome threads down the tail and into the cell
            inside = cell.point("body") + RIGHT * 0.45
            injected = thread(contact + UP * 0.15, inside, amp=0.16, waves=6,
                              color=PALETTE["rna"], width=4)
            self.sfx("whoosh", gain=0.8)
            self.play(Create(injected), run_time=1.4)
            self.pace(beat, 0.44)

            # and coils up loose inside it
            coil = thread(inside + LEFT * 0.75 + DOWN * 0.42, inside + RIGHT * 0.65 + DOWN * 0.3,
                          amp=0.24, waves=5, color=PALETTE["rna"], width=4)
            self.play(Transform(injected, coil), FadeOut(phage, shift=UP * 0.3),
                      run_time=1.0)
            self.pace(beat, 0.48)

            new_array = CRISPRArray(4, spacer_w=0.7, h=0.36).scale(0.9)
            new_array.move_to(array)
            new_array.spacers[0].set_fill(PALETTE["virus"], 1)
            # the captured genome is filed into the array as a new spacer
            self.play(Transform(injected, new_array.spacers[0].copy()), run_time=1.1)
            self.sfx("pop")
            self.play(Transform(array, new_array), FadeOut(injected), run_time=1.0)
            survived = chip("a new spacer: the virus that failed", PALETTE["virus"], font_size=21)
            survived.next_to(cell, UP, buff=0.45)
            self.play(FadeIn(survived, shift=DOWN * 0.15), run_time=1.0)
            self.pace(beat, 0.56)
            self.play(FadeOut(survived), FadeOut(label), run_time=0.6)

            guide = Strand("GACGCAUAAAGAUGAGACG", kind="rna", spacing=0.3, size=0.26,
                           show_letters=False)
            guide.next_to(array, DOWN, buff=0.7)
            guide_tag = chip("guide RNA", PALETTE["rna"], font_size=20)
            guide_tag.next_to(guide, RIGHT, buff=0.35)
            self.play(Create(guide), FadeIn(guide_tag), run_time=1.6)
            self.pace(beat, 0.66)
            cell.stop_turning()
            self.play(FadeOut(VGroup(array, guide, guide_tag)), FadeOut(cell), run_time=0.8)

            reveal = self.molecule("cas9_guide_reveal", height=5.1).shift(DOWN * 0.3 + LEFT * 1.8)
            self.play(FadeIn(reveal), run_time=1.0)
            prot = self.label_layer(reveal, "protein", "Cas9", color=PALETTE["protein"])
            rna = self.label_layer(reveal, "rna", "guide RNA", color=PALETTE["rna"])
            self.play(FadeIn(prot), run_time=0.5)
            self.play(FadeIn(rna), run_time=0.5)
            # one pass at the clip's own frame rate: the protein ghosts away and
            # the guide RNA threaded through it comes forward
            self.play(PlayClip(reveal, run_time=reveal.duration))
            self.pace(beat, 0.84)

            poster = chip("the protein carries it like a wanted poster",
                          PALETTE["protein"], font_size=20)
            poster.to_edge(RIGHT, buff=0.6).shift(UP * 1.2)
            self.play(FadeIn(poster, shift=LEFT * 0.2), run_time=0.8)
            self.pace(beat, 0.92)
            back = chip("the same virus comes back", PALETTE["virus"], font_size=20)
            back.next_to(poster, DOWN, buff=0.35).align_to(poster, RIGHT)
            self.play(FadeIn(back, shift=LEFT * 0.2), run_time=0.7)
            cut = chip("and the protein cuts it", PALETTE["bad"], font_size=20)
            cut.next_to(back, DOWN, buff=0.35).align_to(back, RIGHT)
            self.play(FadeIn(cut, shift=LEFT * 0.2), run_time=0.7)
            self.wait(max(0.3, beat.duration - (self.now - beat.start) - 0.5))
        self.clear_citation()
        self.play(FadeOut(VGroup(prot, rna, poster, back, cut)), FadeOut(reveal),
                  FadeOut(header), run_time=0.8)

    # ------------------------------------------------------------------ 3
    def finding_the_site(self):
        header = self.section_card(2, "Finding One Site in a Genome", "the search problem")
        self.cite("Anders et al., 2014")

        seq = "ACGTTGCAGTCCATGGACTTAGCCATGACGGTCAATGCCTTAGGCATCC"
        # ...ATGACGG...: the PAM is the CGG at index 28, protospacer 5' of it
        genome = Duplex(seq, spacing=0.26, size=0.22, gap=0.3, show_letters=False)
        genome.move_to(DOWN * 0.8)
        pam_index = 28

        with self.voiceover("Here is the problem that makes this hard. A human genome is three point two billion letters long. A guide RNA specifies twenty of them. Finding a twenty letter match in three billion sounds like reading the entire genome, and if Cas9 worked that way, a single edit would take years. It does not work that way. Cas9 does not read sequence first. It collides with DNA at random, and at each collision it checks for a motif just three letters long, sitting next to where a target would be. That motif is called the PAM. In the Cas9 that most laboratories use, it is G, G, preceded by any letter at all. A collision that finds no PAM ends in milliseconds, and Cas9 moves on. A collision that does find one triggers something far more expensive. The protein pries the double helix apart right beside the PAM and offers its guide RNA to the exposed strand. If the first few letters next to the PAM pair with the guide, the pairing zips onward, letter by letter. If they do not pair, Cas9 lets go. So the genome is never really searched. It is filtered, by a chain of very cheap rejections, a much smaller number of expensive ones, and in the end a single match.") as beat:
            bdna = self.molecule("dna_spin", height=2.3).move_to(UP * 2.0)
            big = stat("3,200,000,000", "letters in a human genome")
            small = stat("20", "letters in a guide RNA", color=PALETTE["rna"])
            pair = VGroup(big, small).arrange(RIGHT, buff=1.6).move_to(DOWN * 0.6)
            bdna.start_turning(rate=0.8)
            self.play(FadeIn(bdna), run_time=0.9)
            self.play(FadeIn(big, shift=UP * 0.2), run_time=1.4)
            self.play(FadeIn(small, shift=UP * 0.2), run_time=1.4)
            self.pace(beat, 0.11)
            bdna.stop_turning()
            self.play(FadeOut(pair), FadeOut(bdna), run_time=0.7)

            self.sfx("whoosh")
            self.play(Create(genome), run_time=1.8)
            icon = self.molecule("cas9_icon", height=1.5)
            icon.next_to(genome, UP, buff=0.25).align_to(genome, LEFT)
            self.play(FadeIn(icon), run_time=0.6)
            miss = chip("no PAM, let go", MUTED, font_size=20, text_color="#0f1117")
            miss.next_to(genome, UP, buff=1.7)
            self.play(FadeIn(miss), run_time=0.5)
            for i, x in enumerate((6, 13, 19, 25)):
                target = genome.top.tiles[x]
                self.play(icon.animate.next_to(target, UP, buff=0.25), run_time=0.45)
                self.pace(beat, 0.22 + 0.055 * i)
            self.play(FadeOut(miss), run_time=0.3)

            pam = VGroup(*genome.top.tiles[pam_index:pam_index + 3])
            for tile in pam:
                tile.tile.set_fill(PALETTE["highlight"], 1).set_stroke(PALETTE["highlight"], 2)
            halo = glow(VGroup(*[t.tile for t in pam]), PALETTE["highlight"], width=22)
            halo.audit_skip = True
            pam_tag = chip("PAM", PALETTE["highlight"], font_size=20)
            pam_tag.next_to(pam, DOWN, buff=1.1)
            pam_line = Line(pam_tag.get_top(), pam.get_bottom() + DOWN * 0.05,
                            stroke_width=2.5, color=PALETTE["highlight"])
            self.sfx("pop")
            self.play(icon.animate.next_to(pam, UP, buff=0.3), run_time=0.8)
            self.play(FadeIn(halo), FadeIn(pam_tag), Create(pam_line), run_time=1.0)
            self.pace(beat, 0.46)
            self.play(Indicate(pam_tag, scale_factor=1.15,
                               color=PALETTE["highlight"]), run_time=0.7)
            self.pace(beat, 0.52)

            self.sfx("whoosh")
            self.play(genome.unzip(pam_index - 12, pam_index, lift=0.55), run_time=1.6)
            guide = Strand(complement(seq[pam_index - 12:pam_index]), kind="rna",
                           spacing=0.26, size=0.22, show_letters=False)
            guide.next_to(genome.top.tiles[pam_index - 12:pam_index], UP, buff=0.12)
            guide.align_to(genome.top.tiles[pam_index - 12], LEFT)
            guide_tag = chip("guide RNA", PALETTE["rna"], font_size=20)
            guide_tag.next_to(icon, UP, buff=0.25)
            self.play(FadeIn(guide, shift=DOWN * 0.3), FadeIn(guide_tag), run_time=1.3)
            self.pace(beat, 0.60)
            self.play(Indicate(guide_tag, scale_factor=1.12, color=PALETTE["rna"]),
                      run_time=0.7)
            self.pace(beat, 0.66)
            zip_bar = Line(guide.get_left(), guide.get_left(), stroke_width=6,
                           color=PALETTE["good"])
            self.add(zip_bar)
            self.play(zip_bar.animate.put_start_and_end_on(
                guide.get_left() + DOWN * 0.45, guide.get_right() + DOWN * 0.45), run_time=1.6)
            matched = chip("twenty for twenty", PALETTE["good"], font_size=21)
            matched.next_to(genome, DOWN, buff=0.55)
            self.sfx("tick")
            self.play(FadeIn(matched), run_time=0.8)
            self.pace(beat, 0.78)
            self.play(FadeOut(VGroup(genome, guide, zip_bar, matched, pam_tag, pam_line,
                                     halo, guide_tag)), FadeOut(icon), run_time=0.8)

            # the search, summarised, over the machine that does it
            hero = self.molecule("cas9_hero", height=4.9).shift(DOWN * 0.35 + RIGHT * 2.4)
            steps = VGroup(
                chip("collide at random", MUTED, font_size=20, text_color="#0f1117"),
                chip("check three letters", PALETTE["highlight"], font_size=20),
                chip("let go, almost always", MUTED, font_size=20, text_color="#0f1117"),
            ).arrange(DOWN, buff=0.4, aligned_edge=LEFT).to_edge(LEFT, buff=0.8)
            hero.start_turning(rate=0.5)
            self.play(FadeIn(hero), run_time=0.9)
            for i, step in enumerate(steps):
                self.play(FadeIn(step, shift=RIGHT * 0.2), run_time=0.5)
                self.pace(beat, 0.84 + 0.045 * i)
            self.wait(max(1.0, beat.duration - (self.now - beat.start) - 0.6))
        hero.stop_turning()
        self.clear_citation()
        self.play(FadeOut(VGroup(steps, header)), FadeOut(hero), run_time=0.8)

    # ------------------------------------------------------------------ 4
    def the_lock_turns(self):
        header = self.section_card(3, "The Lock Turns", "the R-loop is the trigger")
        self.cite("Nishimasu et al., 2014")

        with self.voiceover("When the pairing runs all the way, something physical happens that is worth being precise about. The guide RNA is now held against one strand of the DNA in a hybrid, RNA on one side, DNA on the other. The strand it displaced has nowhere to go, so it hangs out in a loop. Structural biologists call the whole arrangement an R-loop, and it was seeing this structure that explained why Cas9 behaves the way it does. The R-loop is not just a consequence of binding. It is the trigger. Completing it forces the protein to change shape, swinging one of its cutting domains into position against the DNA. An almost correct guide, matching seventeen letters instead of twenty, can still bind. What it often cannot do is complete the loop well enough to throw that switch. The protein sits on the target and does nothing. So Cas9 checks its answer twice, once by base pairing and once by whether the resulting shape fits. That second check is doing a great deal of the work, and it is the reason this protein is useful rather than merely sticky.") as beat:
            clip = self.molecule("rloop_reveal", height=5.6).shift(DOWN * 0.25 + LEFT * 1.3)
            self.play(FadeIn(clip), run_time=1.0)
            # The clip runs at its own 24fps in short bursts tied to the narration,
            # rather than one pass stretched over a minute, which only stutters.
            self.play(PlayClip(clip, 0.0, 0.30, run_time=2.6))
            self.pace(beat, 0.10)

            rna_tag = self.label_layer(clip, "rna", "guide RNA", color=PALETTE["rna"])
            tgt_tag = self.label_layer(clip, "target", "target strand", color=PALETTE["dna"])
            self.play(FadeIn(rna_tag), run_time=0.6)
            self.play(FadeIn(tgt_tag), run_time=0.6)

            def column(*items, buff=0.32):
                """A block of notes in the clear space to the right of the clip."""
                g = VGroup(*items).arrange(DOWN, buff=buff, aligned_edge=RIGHT)
                if g.width > 4.7:
                    g.scale_to_fit_width(4.7)
                return g.move_to([4.35, 1.1, 0])

            phase_a = column(
                chip("RNA paired to DNA", PALETTE["good"], font_size=20),
                chip("the other strand pushed out", PALETTE["dna2"], font_size=20),
                chip("= R-loop", PALETTE["good"], font_size=24),
            )
            self.play(FadeIn(phase_a[0], shift=LEFT * 0.2), run_time=0.7)
            self.pace(beat, 0.22)

            self.play(PlayClip(clip, 0.30, 0.52, run_time=1.9))
            disp_tag = self.label_layer(clip, "nontarget", "displaced strand",
                                        color=PALETTE["dna2"])
            self.play(FadeIn(disp_tag), FadeIn(phase_a[1], shift=LEFT * 0.2), run_time=0.8)
            self.pace(beat, 0.33)

            pam_tag = self.label_layer(clip, "pam", "PAM", direction=DOWN,
                                       color=PALETTE["highlight"])
            self.play(FadeIn(pam_tag), run_time=0.6)
            self.play(FadeIn(phase_a[2], scale=1.1), run_time=0.8)
            self.pace(beat, 0.44)

            self.play(PlayClip(clip, 0.52, 0.74, run_time=1.9))
            self.play(FadeOut(phase_a), run_time=0.5)
            trigger = Text("not a consequence \u2014 the trigger", font_size=26,
                           color=PALETTE["highlight"], weight="BOLD")
            swing = Arc(radius=0.75, start_angle=PI * 0.8, angle=-PI * 0.6,
                        stroke_width=6, color=PALETTE["highlight"])
            swing_tag = chip("a cutting domain swings in", PALETTE["highlight"], font_size=19)
            phase_b = column(trigger, swing, swing_tag, buff=0.42)
            self.sfx("rise")
            self.play(Write(phase_b[0]), run_time=1.0)
            self.pace(beat, 0.56)
            self.play(Create(phase_b[1]), run_time=0.8)
            self.play(FadeIn(phase_b[2]), run_time=0.5)
            self.pace(beat, 0.66)

            self.play(PlayClip(clip, 0.74, 1.0, run_time=2.2))
            self.play(FadeOut(phase_b), run_time=0.5)
            phase_c = column(
                chip("17 of 20 \u2014 still binds", MUTED, font_size=20, text_color="#0f1117"),
                chip("never throws the switch", PALETTE["bad"], font_size=20),
                chip("\u2713  the letters pair", PALETTE["good"], font_size=19),
                chip("\u2713  the shape fits", PALETTE["good"], font_size=19),
            )
            self.play(FadeIn(phase_c[0], shift=LEFT * 0.2), run_time=0.7)
            self.pace(beat, 0.78)
            self.play(FadeIn(phase_c[1], shift=UP * 0.15), run_time=0.8)
            self.pace(beat, 0.88)
            self.play(LaggedStart(FadeIn(phase_c[2], shift=LEFT * 0.2),
                                  FadeIn(phase_c[3], shift=LEFT * 0.2),
                                  lag_ratio=0.5), run_time=1.3)
            tail = max(0.6, beat.duration - (self.now - beat.start) - 0.6)
            self.play(PlayClip(clip, 0.0, 0.22, run_time=tail))
        tags = VGroup(rna_tag, tgt_tag, disp_tag, pam_tag, phase_c)
        self.clear_citation()
        self.play(FadeOut(tags), FadeOut(clip), FadeOut(header), run_time=0.7)

    # ------------------------------------------------------------------ 5
    def two_blades(self):
        header = self.section_card(4, "Two Blades, One Cut", "one protein, two nucleases")
        self.cite("Jínek et al., 2012")

        with self.voiceover("Cas9 cuts both strands of the double helix, but not with one blade. It has two cutting sites, in two different parts of the protein, and they are not related to each other. One is called HNH. It sits against the strand that is paired with the guide RNA and cuts that strand. The other is called RuvC. It is assembled from three separate pieces of the protein chain that fold together, and it cuts the displaced strand, the one hanging out in the loop. The two cuts land within a base pair of each other, about three letters in from the PAM, which leaves a clean, blunt break straight across the helix. This is the detail that made Cas9 programmable. Earlier gene editing tools existed, but their targeting came from the protein itself, so aiming at a new site meant engineering a new protein, which took months. In Cas9, the cutting machinery and the aiming are separate. The blades never change. To aim somewhere else, you change twenty letters of RNA, which can be ordered overnight.") as beat:
            lobes = self.molecule("cas9_lobes", height=5.0).shift(DOWN * 0.2 + LEFT * 1.8)
            self.sfx("pop")
            self.play(FadeIn(lobes), run_time=0.9)
            lobe_tags = VGroup(
                self.label_layer(lobes, "rec", "recognition lobe", direction=UP,
                                 color=PALETTE["protein"], font_size=20),
                self.label_layer(lobes, "nuc", "nuclease lobe", direction=RIGHT,
                                 color=PALETTE["virus"], font_size=20),
            )
            self.play(LaggedStart(*[FadeIn(t) for t in lobe_tags], lag_ratio=0.35), run_time=1.2)
            self.play(PlayClip(lobes, run_time=lobes.duration))
            self.play(FadeOut(lobe_tags), FadeOut(lobes), run_time=0.6)

            clip = self.molecule("nuclease_sites", height=5.2).shift(DOWN * 0.2 + LEFT * 2.6)
            self.play(FadeIn(clip), run_time=1.0)
            # auto direction: each tag leaves by the side its domain is already on,
            # so the leader line never rakes back across the guide RNA
            hnh = self.label_layer(clip, "hnh", "HNH", color=PALETTE["highlight"])
            ruvc = self.label_layer(clip, "ruvc", "RuvC", color=PALETTE["virus"])
            self.play(FadeIn(hnh), run_time=0.6)
            self.play(FadeIn(ruvc), run_time=0.6)

            notes = VGroup(
                chip("HNH  cuts the paired strand", PALETTE["highlight"], font_size=20),
                chip("RuvC  cuts the displaced strand", PALETTE["virus"], font_size=20),
            ).arrange(DOWN, buff=0.35, aligned_edge=LEFT)
            notes.to_edge(RIGHT, buff=0.5).shift(UP * 1.4)
            self.play(LaggedStart(*[FadeIn(n, shift=LEFT * 0.2) for n in notes],
                                  lag_ratio=0.4), run_time=1.4)
            self.play(PlayClip(clip, run_time=clip.duration))
            self.pace(beat, 0.36)
            self.play(Indicate(hnh, scale_factor=1.12, color=PALETTE["highlight"]),
                      run_time=0.6)
            self.play(Indicate(ruvc, scale_factor=1.12, color=PALETTE["virus"]),
                      run_time=0.6)
            self.pace(beat, 0.42)
            unrelated = chip("two unrelated blades, one machine", MUTED, font_size=19,
                             text_color="#0f1117")
            unrelated.next_to(notes, DOWN, buff=0.45).align_to(notes, LEFT)
            self.play(FadeIn(unrelated, shift=LEFT * 0.2), run_time=0.8)
            self.pace(beat, 0.50)
            self.play(FadeOut(VGroup(hnh, ruvc, notes, unrelated)), FadeOut(clip),
                      run_time=0.7)

            seq = "CCAGCGTCTCATCTAGGTGCGCC"   # PAM = AGG at index 14
            lad = Duplex(seq, spacing=0.46, size=0.38, gap=0.5, font_size=18)
            lad.scale(0.92).move_to(DOWN * 0.3)
            pam = VGroup(*lad.top.tiles[14:17])
            for t in pam:
                t.tile.set_fill(PALETTE["highlight"], 1).set_stroke(PALETTE["highlight"], 2)
            pam_tag = chip("PAM", PALETTE["highlight"], font_size=18).next_to(pam, UP, buff=0.45)
            self.play(FadeIn(lad), FadeIn(pam_tag), run_time=1.4)
            cut_x = (lad.top.tiles[10].get_center()[0] + lad.top.tiles[11].get_center()[0]) / 2
            cut = DashedLine([cut_x, lad.get_top()[1] + 0.25, 0],
                             [cut_x, lad.get_bottom()[1] - 0.25, 0],
                             stroke_width=4, color=PALETTE["highlight"], dash_length=0.12)
            sc = scissors().next_to(cut, UP, buff=0.1)
            self.pace(beat, 0.55)
            self.sfx("snap")
            self.play(Create(cut), FadeIn(sc), run_time=0.9)
            spark = burst(cut.get_center(), PALETTE["highlight"])
            self.play(FadeIn(spark, scale=1.4), run_time=0.5)
            left = VGroup(*lad.top.tiles[:11], *lad.bottom.tiles[:11], *lad.rungs[:11])
            right = VGroup(*lad.top.tiles[11:], *lad.bottom.tiles[11:], *lad.rungs[11:])
            self.sfx("whoosh", gain=0.8)
            self.play(left.animate.shift(LEFT * 0.5), right.animate.shift(RIGHT * 0.5),
                      FadeOut(sc), FadeOut(cut), FadeOut(spark), run_time=1.0)
            blunt = chip("a blunt break, three letters from the PAM", PALETTE["ink"],
                         font_size=20, text_color="#0f1117")
            blunt.to_edge(DOWN, buff=0.5)
            self.play(FadeIn(blunt), run_time=0.8)
            self.pace(beat, 0.72)
            self.play(FadeOut(VGroup(lad, blunt, pam_tag)), run_time=0.7)

            blades = VGroup(
                chip("HNH", PALETTE["highlight"], font_size=22),
                chip("RuvC", PALETTE["virus"], font_size=22),
            ).arrange(RIGHT, buff=0.4)
            fixed = VGroup(blades, Text("never change", font_size=22, color=MUTED))
            fixed.arrange(DOWN, buff=0.3).move_to(LEFT * 3.4 + UP * 0.4)
            aim = Strand("GACGCATAAAGATGAGACG", spacing=0.34, size=0.28, font_size=15,
                         backbone_color=PALETTE["rna"])
            aim_tag = Text("change these twenty letters", font_size=22, color=PALETTE["rna"])
            aiming = VGroup(aim, aim_tag).arrange(DOWN, buff=0.35)
            aiming.move_to(RIGHT * 2.9 + UP * 0.4)
            divider = Line(UP * 1.6, DOWN * 1.6, stroke_width=2, color="#2a3142")
            self.sfx("chime")
            self.play(FadeIn(fixed), Create(divider), run_time=1.1)
            self.pace(beat, 0.82)
            self.play(FadeIn(aiming), run_time=1.0)
            self.pace(beat, 0.89)
            swap = Strand("TTCAGCGCATTACCGGATC", spacing=0.34, size=0.28, font_size=15,
                          backbone_color=PALETTE["rna"])
            swap.move_to(aim)
            self.play(Transform(aim, swap), run_time=1.3)
            self.pace(beat, 0.95)
            overnight = chip("ordered overnight", PALETTE["good"], font_size=20)
            overnight.next_to(aiming, DOWN, buff=0.7)
            self.play(FadeIn(overnight, shift=UP * 0.2), run_time=0.8)
            self.wait(max(0.6, beat.duration - (self.now - beat.start) - 0.8))
        self.clear_citation()
        self.play(FadeOut(VGroup(fixed, divider, aiming, overnight)), FadeOut(header),
                  run_time=0.8)

    # ------------------------------------------------------------------ 6
    def the_repair(self):
        header = self.section_card(5, "What the Cell Does Next", "the cell does the editing")
        self.cite("Cong et al., 2013")

        with self.voiceover("Cas9 makes a cut. It does not edit anything. Everything we call gene editing is done afterwards, by the cell's own repair machinery, and the editor mostly chooses which repair pathway is likely to run. The fast pathway simply pushes the two broken ends back together. It is called non homologous end joining, it runs constantly, and it is slightly sloppy. Every so often it loses or gains a few letters at the join. Inside a gene, that shift usually scrambles every codon downstream, and the protein is never made. If the goal is to switch a gene off, that sloppiness is the mechanism. The second pathway is more careful. If the cell can find another piece of DNA that matches the sequence around the break, it will copy from it. Supply a template, and the cell will write your sequence into the genome. This is how a mutation gets corrected rather than merely broken. The catch is that this pathway is much rarer, and in cells that have stopped dividing, like most neurons and muscle, it is largely unavailable. In 2013, two groups showed the whole system working in human cells. Within a year, laboratories everywhere were using it.") as beat:
            broken = VGroup(
                Rectangle(width=2.6, height=0.5).set_fill(PALETTE["dna"], 0.35).set_stroke(PALETTE["dna"], 3),
                Rectangle(width=2.6, height=0.5).set_fill(PALETTE["dna"], 0.35).set_stroke(PALETTE["dna"], 3),
            ).arrange(RIGHT, buff=0.7).move_to(UP * 2.2)
            cut_mark = chip("double-strand break", PALETTE["highlight"], font_size=19)
            cut_mark.next_to(broken, UP, buff=0.3)
            self.play(FadeIn(broken), FadeIn(cut_mark), run_time=1.2)
            self.pace(beat, 0.08)

            lb = Line(broken.get_center() + DOWN * 0.3, [-3.4, 0.9, 0], stroke_width=3, color=MUTED)
            rb = Line(broken.get_center() + DOWN * 0.3, [3.4, 0.9, 0], stroke_width=3, color=MUTED)
            self.play(Create(lb), Create(rb), run_time=0.9)
            self.pace(beat, 0.16)

            # left: end joining
            nhej_title = chip("end joining", PALETTE["bad"], font_size=21).move_to([-3.4, 0.5, 0])
            nhej = VGroup(*[BaseTile(c, 0.34, True, 16) for c in "GCATTGCA"])
            nhej.arrange(RIGHT, buff=0.04).next_to(nhej_title, DOWN, buff=0.5)
            self.play(FadeIn(nhej_title), FadeIn(nhej), run_time=1.0)
            self.pace(beat, 0.24)
            self.play(Indicate(nhej_title, scale_factor=1.12, color=PALETTE["bad"]),
                      run_time=0.6)
            self.pace(beat, 0.3)
            lost = VGroup(*nhej[3:5])
            self.play(lost.animate.set_opacity(0.15).shift(DOWN * 0.5), run_time=0.7)
            self.play(FadeOut(lost), run_time=0.3)
            rest = VGroup(*nhej[:3], *nhej[5:])
            self.play(rest.animate.arrange(RIGHT, buff=0.04).move_to(nhej.get_center()),
                      run_time=0.7)
            broke_tag = Text("frame shifts, protein never made", font_size=19, color=PALETTE["bad"])
            broke_tag.next_to(rest, DOWN, buff=0.4)
            self.play(FadeIn(broke_tag), run_time=0.7)
            self.pace(beat, 0.42)
            self.play(Circumscribe(rest, color=PALETTE["bad"], buff=0.12,
                                   run_time=1.0, fade_out=True))
            self.pace(beat, 0.5)

            # right: template repair
            hdr_title = chip("template repair", PALETTE["good"], font_size=21).move_to([3.4, 0.5, 0])
            hdr = VGroup(*[BaseTile(c, 0.34, True, 16) for c in "GCATTGCA"])
            hdr.arrange(RIGHT, buff=0.04).next_to(hdr_title, DOWN, buff=0.5)
            donor = VGroup(*[BaseTile(c, 0.3, False, 14) for c in "GCAGTGCA"])
            donor.arrange(RIGHT, buff=0.04).next_to(hdr, DOWN, buff=0.45)
            donor_tag = Text("supplied template", font_size=18, color=PALETTE["good"])
            donor_tag.next_to(donor, DOWN, buff=0.3)
            self.play(FadeIn(hdr_title), FadeIn(hdr), run_time=1.0)
            self.pace(beat, 0.57)
            self.play(Indicate(hdr_title, scale_factor=1.12, color=PALETTE["good"]),
                      run_time=0.6)
            self.pace(beat, 0.63)
            self.play(FadeIn(donor), FadeIn(donor_tag), run_time=0.8)
            self.pace(beat, 0.70)
            align = Arrow(donor[3].get_top(), hdr[3].get_bottom(), buff=0.08,
                          stroke_width=3, color=PALETTE["good"])
            self.play(GrowArrow(align), run_time=0.7)
            self.pace(beat, 0.78)
            fixed = BaseTile("G", 0.34, True, 16).move_to(hdr[3])
            self.play(Transform(hdr[3], fixed), Flash(hdr[3], color=PALETTE["good"]), run_time=0.9)
            self.pace(beat, 0.86)
            self.play(FadeOut(align), run_time=0.4)
            rare = Text("rarer, and mostly unavailable in cells that do not divide",
                        font_size=19, color=MUTED)
            rare.next_to(donor_tag, DOWN, buff=0.35)
            if rare.width > 6.6:
                rare.scale_to_fit_width(6.6)
            self.sfx("tick", gain=0.7)
            self.play(FadeIn(rare), run_time=0.8)
            self.pace(beat, 0.90)
            self.play(Indicate(rare, scale_factor=1.04, color=MUTED), run_time=0.7)
            year = Text("2013: the whole system, working in human cells",
                        font_size=22, color=PALETTE["protein"])
            year.next_to(rare, DOWN, buff=0.45)       # not above `broken`: the
            self.pace(beat, 0.93)                     # break label already lives there
            self.play(FadeIn(year, shift=UP * 0.15), run_time=0.8)
            self.wait(max(0.4, beat.duration - (self.now - beat.start) - 0.6))
        self.clear_citation()
        everything = VGroup(broken, cut_mark, lb, rb, nhej_title, rest, broke_tag,
                            hdr_title, hdr, donor, donor_tag, rare, year, header)
        self.play(FadeOut(everything), run_time=0.8)

    # ------------------------------------------------------------------ 7
    def limits(self):
        header = self.section_card(6, "Precision and Its Limits", "what went wrong, and what came next")
        self.cite("Fu et al., 2013")

        with self.voiceover("None of this is as clean in a cell as it is in a diagram. The same year that human editing was demonstrated, careful work showed that Cas9 also cuts at sites that resemble the target but do not match it, sometimes with several mismatched letters, and sometimes at rates comparable to the intended site. Those are off target cuts, and in a therapy they are the thing to worry about, because a double strand break in the wrong gene is not easily undone. That finding shaped the decade that followed. One answer was to stop cutting both strands at all. In 2016, a base editor was built by disabling Cas9's blades and bolting on an enzyme that chemically converts one letter into another, using the protein only to find the site and open the helix. No break, no repair lottery, one letter changed. The clinical endpoint arrived faster than most people expected. In 2020, results were published for patients with sickle cell disease and beta thalassemia, whose own blood stem cells had been edited outside the body and returned to them. The edit does not repair the broken gene. It switches a fetal one back on, which is a reminder that the useful move is often not the obvious one. A treatment built on that approach has since been approved.") as beat:
            guide_seq = "GACGCATAAAGATGAGACG"
            off_seq = "GACGCTTAAAGTTGAGACG"
            g = Strand(guide_seq, spacing=0.4, size=0.34, font_size=16,
                       backbone_color=PALETTE["rna"])
            o = Strand(off_seq, spacing=0.4, size=0.34, font_size=16)
            stack = VGroup(g, o).arrange(DOWN, buff=0.5).move_to(UP * 0.9)
            glabel = chip("guide", PALETTE["rna"], font_size=18).next_to(g, LEFT, buff=0.3)
            olabel = chip("a site that is nearly right", MUTED, font_size=18,
                          text_color="#0f1117").next_to(o, DOWN, buff=0.4)
            self.play(FadeIn(stack), FadeIn(glabel), FadeIn(olabel), run_time=1.6)
            self.pace(beat, 0.08)
            crosses = VGroup()
            for i, (a, b) in enumerate(zip(guide_seq, off_seq)):
                if a != b:
                    x = Text("x", font_size=22, color=PALETTE["bad"], weight="BOLD")
                    x.move_to((g.tiles[i].get_bottom() + o.tiles[i].get_top()) / 2)
                    crosses.add(x)
            self.play(LaggedStart(*[FadeIn(c, scale=1.6) for c in crosses], lag_ratio=0.25),
                      run_time=1.2)
            warn = chip("cut anyway: an off-target", PALETTE["bad"], font_size=21)
            warn.next_to(olabel, DOWN, buff=0.4)
            self.sfx("thud", gain=0.8)
            self.play(FadeIn(warn), run_time=0.8)
            self.pace(beat, 0.20)
            self.play(LaggedStart(*[Indicate(c, scale_factor=1.5, color=PALETTE["bad"])
                                    for c in crosses], lag_ratio=0.18), run_time=1.1)
            self.pace(beat, 0.26)
            self.play(FadeOut(VGroup(stack, glabel, olabel, crosses, warn)), run_time=0.8)

            self.clear_citation()
            self.cite("Komor et al., 2016")
            blade_free = VGroup(
                Circle(radius=0.9).set_fill(PALETTE["protein"], 0.3).set_stroke(PALETTE["protein"], 3),
                Text("Cas9", font_size=22, color=INK),
            )
            blade_free[1].move_to(blade_free[0])
            enzyme = RoundedRectangle(width=1.7, height=0.8, corner_radius=0.18)
            enzyme.set_fill(PALETTE["good"], 0.35).set_stroke(PALETTE["good"], 3)
            enzyme_t = Text("deaminase", font_size=18, color=INK).move_to(enzyme)
            editor = VGroup(blade_free, VGroup(enzyme, enzyme_t)).arrange(RIGHT, buff=0.25)
            editor.move_to(UP * 1.4)
            no_cut = chip("blades switched off", MUTED, font_size=19, text_color="#0f1117")
            no_cut.next_to(editor, UP, buff=0.35)
            self.sfx("pop")
            self.play(FadeIn(editor), FadeIn(no_cut), run_time=1.4)
            self.pace(beat, 0.34)
            self.play(Indicate(blade_free, scale_factor=0.9, color=MUTED), run_time=0.7)
            self.play(Indicate(VGroup(enzyme, enzyme_t), scale_factor=1.1,
                               color=PALETTE["good"]), run_time=0.7)
            self.pace(beat, 0.4)
            before = BaseTile("C", 0.6, True, 26)
            after = BaseTile("T", 0.6, True, 26)
            arrow = Arrow(LEFT * 0.4, RIGHT * 0.4, buff=0, stroke_width=4, color=ACCENT)
            flip = VGroup(before, arrow, after).arrange(RIGHT, buff=0.4)
            flip.next_to(editor, DOWN, buff=0.9)
            self.play(FadeIn(before), run_time=0.5)
            self.play(GrowArrow(arrow), run_time=0.4)
            self.play(FadeIn(after, scale=1.3), Flash(after, color=ACCENT), run_time=0.7)
            self.pace(beat, 0.47)
            self.play(Indicate(flip, scale_factor=1.08, color=ACCENT), run_time=0.8)
            self.pace(beat, 0.52)
            one = Text("no break, one letter changed", font_size=20, color=PALETTE["good"])
            one.next_to(flip, DOWN, buff=0.45)
            self.sfx("chime")
            self.play(FadeIn(one), run_time=0.7)
            self.pace(beat, 0.56)
            self.play(Circumscribe(flip, color=PALETTE["good"], buff=0.18,
                                   run_time=1.0, fade_out=True))
            self.pace(beat, 0.62)
            self.play(FadeOut(VGroup(editor, no_cut, flip, one)), run_time=0.8)

            self.clear_citation()
            self.cite("Frangoul et al., 2020")
            steps = VGroup(
                chip("cells taken out", PALETTE["protein"], font_size=20),
                chip("edited", ACCENT, font_size=20),
                chip("returned", PALETTE["good"], font_size=20),
            ).arrange(RIGHT, buff=0.9).move_to(UP * 1.0)
            arrows = VGroup(*[Arrow(steps[i].get_right(), steps[i + 1].get_left(), buff=0.12,
                                    stroke_width=3, color=MUTED) for i in range(2)])
            self.play(LaggedStart(FadeIn(steps[0]), GrowArrow(arrows[0]), FadeIn(steps[1]),
                                  GrowArrow(arrows[1]), FadeIn(steps[2]), lag_ratio=0.55),
                      run_time=2.6)
            self.pace(beat, 0.72)
            self.play(LaggedStart(*[Indicate(st, scale_factor=1.1, color=ACCENT)
                                    for st in steps], lag_ratio=0.3), run_time=1.3)
            self.pace(beat, 0.8)
            switch = body("The edit does not repair the broken gene.\nIt switches a fetal one back on.",
                          size=26, width=10.0)
            switch.next_to(steps, DOWN, buff=0.9)
            self.play(FadeIn(switch, shift=UP * 0.2), run_time=1.2)
            self.pace(beat, 0.86)
            self.play(Indicate(switch, scale_factor=1.05, color=PALETTE["good"]),
                      run_time=0.9)
            self.pace(beat, 0.92)
            approved = chip("approved as a therapy in 2023", PALETTE["good"], font_size=21)
            approved.next_to(switch, DOWN, buff=0.6)
            self.play(FadeIn(approved, shift=UP * 0.2), run_time=0.9)
            self.wait(max(0.4, beat.duration - (self.now - beat.start) - 0.6))
        self.clear_citation()
        self.play(FadeOut(VGroup(steps, arrows, switch, approved, header)), run_time=0.8)

    # ------------------------------------------------------------------ 8
    def outro(self):
        self.chapter("What next?")
        card = self.outro_card(accent=ACCENT)   # the channel's sign-off plays silent
        self.wait(2.4)
        self.play(FadeOut(card), run_time=0.8)
