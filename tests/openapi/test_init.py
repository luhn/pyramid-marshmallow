import pytest
from pyramid.config import Configurator

from pyramid_marshmallow.openapi.spec import ISpecGenerator, SpecGenerator


class TestIncludeme:
    @pytest.fixture(autouse=True)
    def _setup(self):
        self.config = Configurator()
        self.config.include("pyramid_marshmallow.openapi")
        self.config.commit()

    def test_registers_generator(self):
        generator = self.config.registry.getUtility(ISpecGenerator)
        assert isinstance(generator, SpecGenerator)
        assert generator.registry is self.config.registry
